#!/usr/bin/env python3
"""Select a random sample of phenotype cohorts for benchmarking.

Usage::

    python scripts/select_sample.py --seed 64374 --size 100

Reads the full phenotype manifest and JSON directory produced by
``export_phenotypes.R`` and copies a seeded random subset into
``test_phenotypes/``.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
TEST_DIR = REPO_ROOT / "test_phenotypes"
DEFAULT_MANIFEST = REPO_ROOT.parent / "benchmark_output" / "phenotype_manifest.csv"
DEFAULT_JSON_DIR = REPO_ROOT.parent / "benchmark_output" / "phenotype_jsons"


def main() -> None:
    parser = argparse.ArgumentParser(description="Sample phenotype cohorts for benchmarking")
    parser.add_argument(
        "--seed", type=int, default=64374, help="Random seed (OHDSI phone keypad easter egg)"
    )
    parser.add_argument("--size", type=int, default=100, help="Number of cohorts to sample")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=DEFAULT_MANIFEST,
        help="Path to full phenotype_manifest.csv",
    )
    parser.add_argument(
        "--json-dir",
        type=Path,
        default=DEFAULT_JSON_DIR,
        help="Directory containing all phenotype JSON files",
    )
    args = parser.parse_args()

    if not args.manifest.exists():
        print(f"Manifest not found: {args.manifest}")
        print("Run 'Rscript export_phenotypes.R' first.")
        return

    full_manifest = pd.read_csv(args.manifest)
    print(f"Full phenotype library: {len(full_manifest)} cohorts")

    sample = full_manifest.sample(n=min(args.size, len(full_manifest)), random_state=args.seed)
    print(f"Sampled {len(sample)} cohorts (seed={args.seed})")

    TEST_DIR.mkdir(parents=True, exist_ok=True)

    sample_manifest = sample[["cohortId", "cohortName"]].rename(
        columns={"cohortId": "cohort_id", "cohortName": "cohort_name"}
    )
    sample_manifest.sort_values("cohort_id", inplace=True)
    sample_manifest.to_csv(TEST_DIR / "manifest.csv", index=False)
    print(f"  Wrote {len(sample_manifest)} rows to {TEST_DIR / 'manifest.csv'}")

    source_dir = Path(args.json_dir)
    copied = 0
    for _, row in sample.iterrows():
        cohort_id = int(row["cohortId"])
        src = source_dir / f"{cohort_id}.json"
        if src.exists():
            shutil.copy2(src, TEST_DIR / f"{cohort_id}.json")
            copied += 1
    print(f"  Copied {copied} JSON files to {TEST_DIR}")


if __name__ == "__main__":
    main()
