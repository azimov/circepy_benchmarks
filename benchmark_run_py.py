#!/usr/bin/env python3
"""Runnable Python benchmark of PhenotypeLibrary cohorts.

Usage::

    # Use pre-committed test phenotypes (standalone, no R required)
    python benchmark_run_py.py

    # Use full phenotype library (requires prior 'Rscript export_phenotypes.R')
    python benchmark_run_py.py --phenotype-dir benchmark_output/phenotype_jsons

    # Sample 100 cohorts with specific seed
    python benchmark_run_py.py --sample-size 100 --seed 64374

    # Databricks (set DATABRICKS_HOST, DATABRICKS_HTTP_PATH, DATABRICKS_TOKEN)
    python benchmark_run_py.py --backend databricks

Output (written to *benchmark_output/*)::

    py_checksum_times.csv  -- per-phenotype generation timing and status
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import pandas as pd
from _backend import connect_backend

from circe.cohort_definition_set import CohortDefinitionSet, generate_cohort_set
from circe.cohortdefinition import CohortExpression

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)

logging.getLogger("circe").setLevel(logging.INFO)

for logger_name in (
    "databricks",
    "databricks.sql",
    "databricks.sql.client",
    "databricks.sql.http",
    "urllib3",
):
    logging.getLogger(logger_name).setLevel(logging.WARNING)

REPO_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = REPO_ROOT / "benchmark_output"
DEFAULT_PHENOTYPE_DIR = REPO_ROOT / "test_phenotypes"
RESULTS_CSV = OUTPUT_DIR / "py_checksum_times.csv"


def _read_manifest(path: Path) -> pd.DataFrame:
    """Read a phenotype manifest CSV, handling both column naming conventions."""
    df = pd.read_csv(path)
    for src, dst in [("cohort_id", "cohortId"), ("cohort_name", "cohortName")]:
        if src in df.columns and dst not in df.columns:
            df.rename(columns={src: dst}, inplace=True)
    return df


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Python circe cohort benchmark runner")
    p.add_argument(
        "--backend",
        default="duckdb",
        choices=("duckdb", "databricks"),
        help="Target database backend (default: duckdb)",
    )
    p.add_argument(
        "--phenotype-dir",
        type=Path,
        default=DEFAULT_PHENOTYPE_DIR,
        help="Directory containing phenotype JSONs and manifest.csv",
    )
    p.add_argument(
        "--sample-size",
        type=int,
        default=None,
        help="Number of cohorts to randomly sample from the manifest",
    )
    p.add_argument(
        "--seed",
        type=int,
        default=64374,
        help="Random seed for sampling (default: 64374 — OHDSI phone keypad)",
    )
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    backend_label = args.backend

    # ── 1. Load phenotype definitions ────────────────────────────────────
    phenotype_dir = Path(args.phenotype_dir)
    manifest_path = phenotype_dir / "manifest.csv"

    print("Loading phenotype definitions ...")
    if not manifest_path.exists():
        print(
            f"  {manifest_path} not found. "
            f"Run 'Rscript export_phenotypes.R' or use --phenotype-dir.",
            file=sys.stderr,
        )
        sys.exit(1)

    manifest = _read_manifest(manifest_path)
    print(f"  Manifest has {len(manifest)} cohorts")

    if args.sample_size:
        sample_n = min(args.sample_size, len(manifest))
        manifest = manifest.sample(n=sample_n, random_state=args.seed)
        print(f"  Sampled {len(manifest)} cohorts (seed={args.seed}, size={args.sample_size})")

    cds = CohortDefinitionSet()
    skipped = 0
    for _, row in manifest.iterrows():
        cohort_id = int(row["cohortId"])
        cohort_name = str(row["cohortName"])
        json_path = phenotype_dir / f"{cohort_id}.json"
        if not json_path.exists():
            skipped += 1
            continue
        expression = CohortExpression.model_validate_json(json_path.read_text())
        cds.add(cohort_id=cohort_id, cohort_name=cohort_name, expression=expression)

    if skipped:
        print(f"  Skipped {skipped} cohorts with missing JSON files")
    print(f"  Loaded {len(cds)} cohorts into CohortDefinitionSet")

    # ── 2. Connect to backend ────────────────────────────────────────────
    print(f"Connecting to backend: {backend_label}")
    conn = connect_backend(backend_label)

    # ── 3. Generate cohorts ──────────────────────────────────────────────
    checksum_table = conn.py_checksum_table
    cohort_table = conn.py_cohort_table
    print(f"Generating cohorts (incremental) → {conn.results_schema}.{cohort_table}")
    results = generate_cohort_set(
        cds,
        backend=conn.backend,
        cdm_schema=conn.cdm_schema,
        cohort_table=cohort_table,
        results_schema=conn.results_schema,
        vocabulary_schema=conn.vocabulary_schema,
        incremental=True,
        checksum_table=checksum_table,
        stop_on_error=False,
    )

    # ── 4. Extract timing ────────────────────────────────────────────────
    print("Extracting timing ...")
    rows = []
    for r in results:
        generation_seconds = (r.end_time - r.start_time).total_seconds()
        rows.append(
            {
                "cohort_definition_id": r.cohort_id,
                "cohort_name": r.cohort_name,
                "checksum": r.checksum,
                "status": r.status,
                "generation_seconds": generation_seconds,
                "start_time": r.start_time.isoformat(),
                "end_time": r.end_time.isoformat(),
            }
        )

    df = pd.DataFrame(rows)
    df.to_csv(RESULTS_CSV, index=False)
    print(f"  Wrote {len(df)} rows to {RESULTS_CSV}")

    # ── 5. Summary ────────────────────────────────────────────────────────
    complete_df = df[df["status"] == "COMPLETE"]
    failed_df = df[df["status"] == "FAILED"]
    skipped_df = df[df["status"] == "SKIPPED"]

    print(f"\n{'=' * 55}")
    print(f"Python benchmark complete (backend={backend_label})")
    print(f"  Phenotypes loaded : {len(manifest)}")
    print(f"  COMPLETE          : {len(complete_df)}")
    print(f"  FAILED            : {len(failed_df)}")
    print(f"  SKIPPED           : {len(skipped_df)}")
    if len(complete_df) > 0:
        print(f"  Total time (sum)  : {complete_df['generation_seconds'].sum():.4f}s")
        print(f"  Median per-cohort : {complete_df['generation_seconds'].median():.4f}s")
    print(f"  Timings written to : {RESULTS_CSV}")
    print(f"{'=' * 55}\n")


if __name__ == "__main__":
    main()
