# CircePy Benchmarks

Standalone benchmarking suite for [CircePy](https://github.com/azimov/circepy), measuring cohort generation performance against OMOP CDM databases.

Benchmarks PhenotypeLibrary cohort definitions against DuckDB (local) or Databricks (cloud) using circepy's `generate_cohort_set()` batch API, with optional R `CohortGenerator` cross-validation.

[![Benchmark](https://github.com/azimov/circepy_benchmarks/actions/workflows/benchmark.yml/badge.svg)](https://github.com/azimov/circepy_benchmarks/actions/workflows/benchmark.yml)

## Quick start

```bash
# Clone both repos
git clone git@github.com:azimov/circepy_benchmarks.git
git clone git@github.com:azimov/circepy.git

cd circepy_benchmarks

# Install circepy (editable, from sibling checkout)
pip install -e ../circepy

# Install benchmark Python deps
pip install ibis-framework pandas pyyaml

# 1. Create a minimal test OMOP CDM DuckDB (no R needed)
python scripts/prepare_data.py

# 2. Run Python benchmark (uses pre-committed test phenotypes)
python benchmark_run_py.py

# 3. Analyze results
python benchmark_analyze.py
```

### Full R + Python cross-validation

Requires R >= 4.3 and OHDSI packages:

```bash
# Install R packages (one-time)
Rscript -e '
  install.packages(c("remotes", "dplyr"), repos = "https://cloud.r-project.org")
  remotes::install_github(c(
    "OHDSI/Eunomia",
    "OHDSI/DatabaseConnector",
    "OHDSI/CohortGenerator",
    "OHDSI/PhenotypeLibrary"
  ))
'

# Run with 100-cohort sample (same seed for reproducibility)
Rscript benchmark_run_r.R --sample-size 100 --seed 64374
python benchmark_run_py.py --phenotype-dir benchmark_output/phenotype_jsons --sample-size 100 --seed 64374
python benchmark_analyze.py
```

### Databricks

Set environment variables and use `--backend databricks` on all commands:

```bash
export DATABRICKS_HOST="adb-<workspace>.<region>.databricks.net"
export DATABRICKS_HTTP_PATH="/sql/1.0/warehouses/<warehouse-id>"
export DATABRICKS_TOKEN="..."

Rscript benchmark_run_r.R --backend databricks --sample-size 100 --seed 64374
python benchmark_run_py.py --backend databricks --phenotype-dir benchmark_output/phenotype_jsons --sample-size 100 --seed 64374
python benchmark_analyze.py --backend databricks
```

## CI

The GitHub Actions workflow benchmarks any circepy branch/commit:

```bash
# Manual trigger (benchmark a specific circepy branch)
gh workflow run benchmark.yml -f circepy-ref=feature/my-branch

# Auto: runs on push/PR to main (defaults to circepy develop)
```

The workflow:
- Checks out both repos (benchmarks + circepy at the requested ref)
- Installs Python deps (ibis, pandas, pyyaml) + R OHDSI packages
- Runs R benchmark (Eunomia DuckDB, PhenotypeLibrary, 100-cohort sample)
- Runs Python benchmark against the same data
- Generates comparison report (timing + row-level parity)
- Uploads CSVs + manifest as workflow artifacts

## Files

| File | Language | Purpose |
|------|----------|---------|
| `benchmark_run_py.py` | Python | Runs `generate_cohort_set()` against DuckDB or Databricks |
| `benchmark_run_r.R` | R | Runs R `CohortGenerator` against Eunomia DuckDB or Databricks |
| `benchmark_analyze.py` | Python | Side-by-side comparison: coverage, timing, cross-validation, row-level parity |
| `compare_cohort_outputs.py` | Python | Cross-implementation row-level validator (`CohortComparisonReport`) |
| `_backend.py` | Python | Shared backend connection helpers (DuckDB + Databricks) |
| `export_phenotypes.R` | R | Exports PhenotypeLibrary cohort JSONs + manifest for Python consumption |
| `benchmark_db_config.yaml` | — | Multi-backend database configuration |
| `benchmark_report.qmd` | Quarto | Paper-ready benchmark report with Mermaid diagrams |
| `scripts/prepare_data.py` | Python | Creates minimal OMOP CDM DuckDB (~200 patients) for Python-only runs |
| `scripts/select_sample.py` | Python | Seeded random subset selection from phenotype manifest |
| `test_phenotypes/` | — | 100 pre-sampled cohort definition JSONs (seed=64374) + manifest |

## Output

All runtime output is written to `benchmark_output/`:

| File | Source | Description |
|------|--------|-------------|
| `eunomia.duckdb` | R | Persistent DuckDB with Eunomia GiBleed CDM |
| `circepy_test.duckdb` | Python | Minimal synthetic OMOP CDM (from `prepare_data.py`) |
| `phenotype_jsons/` | R export | One Circe JSON per cohort |
| `phenotype_manifest.csv` | R export | Cohort ID and name mapping |
| `r_checksum_times.csv` | R benchmark | Per-cohort generation timing |
| `py_checksum_times.csv` | Python benchmark | Per-cohort generation timing |

## Incremental mode

Both benchmarks use incremental generation via SHA-256 checksums.
Unchanged cohorts are skipped on re-run; timing from the original run is preserved in the checksum history table.
