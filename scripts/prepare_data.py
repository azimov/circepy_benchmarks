#!/usr/bin/env python3
"""Create a minimal OMOP CDM DuckDB for benchmark development.

Generates a DuckDB file at ``benchmark_output/circepy_test.duckdb`` with a
small synthetic population (~200 patients) and core CDM tables.  Covers
conditions, drugs, visits, procedures, measurements, observations, and a
minimal vocabulary so that cohort concept sets resolve correctly.

Usage::

    python scripts/prepare_data.py
    python scripts/prepare_data.py --patients 500 --seed 42
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta
from pathlib import Path

import ibis
import pandas as pd
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = REPO_ROOT / "benchmark_output"
DB_PATH = OUTPUT_DIR / "circepy_test.duckdb"

# ---------------------------------------------------------------------------
# Well-known OMOP concept IDs (v5.x)
# ---------------------------------------------------------------------------
CONCEPTS: dict[str, tuple[int, str, str, int, str]] = {
    # (concept_id, concept_name, domain_id, vocabulary_id, concept_class_id)
    "t2dm":            (201826, "Type 2 diabetes mellitus", "Condition", 1, "Clinical Finding"),
    "chf":             (319835, "Congestive heart failure", "Condition", 1, "Clinical Finding"),
    "hypertension":    (316866, "Hypertensive disorder", "Condition", 1, "Clinical Finding"),
    "asthma":          (317009, "Asthma", "Condition", 1, "Clinical Finding"),
    "depression":      (440383, "Depressive disorder", "Condition", 1, "Clinical Finding"),
    "diabetes_parent": (4188890, "Diabetes mellitus without complication", "Condition", 1, "Clinical Finding"),
    "diabetes_root":   (201820, "Diabetes mellitus", "Condition", 1, "Clinical Finding"),
    "metformin":       (1503297, "metformin", "Drug", 1, "Ingredient"),
    "metformin_tab":   (4329847, "Metformin 500 mg Oral Tablet", "Drug", 1, "Clinical Drug"),
    "lisinopril":      (1308216, "lisinopril", "Drug", 1, "Ingredient"),
    "albuterol":       (1154343, "albuterol", "Drug", 1, "Ingredient"),
    "inpatient":       (9201, "Inpatient Visit", "Visit", 1, "Visit"),
    "outpatient":      (9202, "Outpatient Visit", "Visit", 1, "Visit"),
    "emergency":       (9203, "Emergency Room Visit", "Visit", 1, "Visit"),
    "male":            (8507, "MALE", "Gender", 1, "Gender"),
    "female":          (8532, "FEMALE", "Gender", 1, "Gender"),
    "bmi":             (3038553, "Body mass index", "Measurement", 1, "LOINC"),
    "glucose":         (3004501, "Glucose measurement", "Measurement", 1, "LOINC"),
    "hb_a1c":          (3004410, "Hemoglobin A1c", "Measurement", 1, "LOINC"),
    "cbc":             (46269806, "Complete blood count", "Procedure", 1, "Procedure"),
    "ecg":             (4034955, "Electrocardiogram", "Procedure", 1, "Procedure"),
    "no_concept":      (0, "No matching concept", "Metadata", 0, "Undefined"),
}


def _concept_df() -> pd.DataFrame:
    rows = []
    for name, (cid, cname, domain, vocab, cls) in CONCEPTS.items():
        rows.append({
            "concept_id": cid,
            "concept_name": cname,
            "domain_id": domain,
            "vocabulary_id": vocab,
            "concept_class_id": cls,
            "standard_concept": "S" if vocab > 0 else None,
            "concept_code": str(cid),
            "valid_start_date": date(1970, 1, 1),
            "valid_end_date": date(2099, 12, 31),
            "invalid_reason": None,
        })
    return pd.DataFrame(rows)


def _concept_ancestor_df() -> pd.DataFrame:
    # T2DM -> diabetes parent -> diabetes root
    return pd.DataFrame([
        {"ancestor_concept_id": 201826, "descendant_concept_id": 201826,
         "min_levels_of_separation": 0, "max_levels_of_separation": 0},
        {"ancestor_concept_id": 4188890, "descendant_concept_id": 201826,
         "min_levels_of_separation": 1, "max_levels_of_separation": 1},
        {"ancestor_concept_id": 201820, "descendant_concept_id": 201826,
         "min_levels_of_separation": 2, "max_levels_of_separation": 2},
        {"ancestor_concept_id": 201820, "descendant_concept_id": 4188890,
         "min_levels_of_separation": 1, "max_levels_of_separation": 1},
    ])


def generate_patients(n_patients: int, rng: np.random.Generator) -> pd.DataFrame:
    base_date = date(2020, 1, 1)
    genders = [8507, 8532]  # male, female
    races = [0, 8516, 8527]  # unknown, white, black

    return pd.DataFrame({
        "person_id": range(1, n_patients + 1),
        "gender_concept_id": rng.choice(genders, n_patients),
        "year_of_birth": rng.integers(1940, 2010, n_patients),
        "month_of_birth": rng.integers(1, 12, n_patients, endpoint=True),
        "day_of_birth": rng.integers(1, 28, n_patients, endpoint=True),
        "birth_datetime": None,
        "race_concept_id": rng.choice(races, n_patients),
        "ethnicity_concept_id": 0,
        "location_id": None,
        "provider_id": None,
        "care_site_id": None,
        "person_source_value": [f"synth-{i}" for i in range(1, n_patients + 1)],
        "gender_source_value": None,
        "gender_source_concept_id": 0,
        "race_source_value": None,
        "race_source_concept_id": 0,
        "ethnicity_source_value": None,
        "ethnicity_source_concept_id": 0,
    })


def generate_visits(
    patients: pd.DataFrame, rng: np.random.Generator, visits_per_patient: int = 5
) -> pd.DataFrame:
    rows = []
    visit_id = 1
    base = date(2020, 1, 1)
    end = date(2023, 12, 31)
    visit_types = [9201, 9202, 9203]  # inpatient, outpatient, ER

    for _, p in patients.iterrows():
        for _ in range(rng.poisson(visits_per_patient)):
            days_offset = rng.integers(0, (end - base).days)
            visit_date = base + timedelta(days=int(days_offset))
            rows.append({
                "visit_occurrence_id": visit_id,
                "person_id": p["person_id"],
                "visit_concept_id": rng.choice(visit_types, p=[0.1, 0.7, 0.2]),
                "visit_start_date": visit_date,
                "visit_start_datetime": None,
                "visit_end_date": visit_date + timedelta(days=rng.integers(0, 5)),
                "visit_end_datetime": None,
                "visit_type_concept_id": 44818518,  # EHR
                "provider_id": None,
                "care_site_id": None,
                "visit_source_value": None,
                "visit_source_concept_id": 0,
                "admitted_from_concept_id": 0,
                "admitted_from_source_value": None,
                "discharged_to_concept_id": 0,
                "discharged_to_source_value": None,
                "preceding_visit_occurrence_id": None,
            })
            visit_id += 1

    return pd.DataFrame(rows)


def generate_conditions(
    patients: pd.DataFrame,
    visits: pd.DataFrame,
    conditions_per_patient: tuple[int, int],
    rng: np.random.Generator,
) -> pd.DataFrame:
    condition_ids = [201826, 319835, 316866, 317009, 440383]
    weights = [0.15, 0.10, 0.30, 0.15, 0.20]  # prevalence-style

    rows = []
    cid = 1
    for _, p in patients.iterrows():
        n_conditions = rng.integers(*conditions_per_patient)
        patient_visits = visits[visits["person_id"] == p["person_id"]]
        if patient_visits.empty:
            continue
        for _ in range(n_conditions):
            visit = patient_visits.sample(1, random_state=rng.bit_generator).iloc[0]
            rows.append({
                "condition_occurrence_id": cid,
                "person_id": p["person_id"],
                "condition_concept_id": rng.choice(condition_ids, p=weights),
                "condition_start_date": visit["visit_start_date"],
                "condition_start_datetime": None,
                "condition_end_date": None,
                "condition_end_datetime": None,
                "condition_type_concept_id": 32020,  # EHR Encounter Diagnosis
                "condition_status_concept_id": 0,
                "stop_reason": None,
                "provider_id": None,
                "visit_occurrence_id": visit["visit_occurrence_id"],
                "visit_detail_id": None,
                "condition_source_value": None,
                "condition_source_concept_id": 0,
                "condition_status_source_value": None,
            })
            cid += 1

    return pd.DataFrame(rows)


def generate_drug_exposures(
    patients: pd.DataFrame,
    visits: pd.DataFrame,
    drugs_per_patient: tuple[int, int],
    rng: np.random.Generator,
) -> pd.DataFrame:
    drug_ids = [1503297, 1308216, 1154343, 4329847]
    weights = [0.15, 0.30, 0.15, 0.10]

    rows = []
    did = 1
    for _, p in patients.iterrows():
        n_drugs = rng.integers(*drugs_per_patient)
        patient_visits = visits[visits["person_id"] == p["person_id"]]
        if patient_visits.empty:
            continue
        for _ in range(n_drugs):
            visit = patient_visits.sample(1, random_state=rng.bit_generator).iloc[0]
            rows.append({
                "drug_exposure_id": did,
                "person_id": p["person_id"],
                "drug_concept_id": rng.choice(drug_ids, p=weights),
                "drug_exposure_start_date": visit["visit_start_date"],
                "drug_exposure_start_datetime": None,
                "drug_exposure_end_date": visit["visit_start_date"] + timedelta(days=30),
                "drug_exposure_end_datetime": None,
                "verbatim_end_date": None,
                "drug_type_concept_id": 38000177,  # Prescription written
                "stop_reason": None,
                "refills": None,
                "quantity": None,
                "days_supply": 30,
                "sig": None,
                "route_concept_id": 0,
                "lot_number": None,
                "provider_id": None,
                "visit_occurrence_id": visit["visit_occurrence_id"],
                "visit_detail_id": None,
                "drug_source_value": None,
                "drug_source_concept_id": 0,
                "route_source_value": None,
                "dose_unit_source_value": None,
            })
            did += 1

    return pd.DataFrame(rows)


def generate_measurements(
    patients: pd.DataFrame,
    visits: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:
    meas_ids = [3038553, 3004501, 3004410]
    rows = []
    mid = 1
    for _, p in patients.iterrows():
        patient_visits = visits[visits["person_id"] == p["person_id"]]
        for _, visit in patient_visits.iterrows():
            for meas_id in rng.choice(meas_ids, size=min(2, len(meas_ids)), replace=False):
                rows.append({
                    "measurement_id": mid,
                    "person_id": p["person_id"],
                    "measurement_concept_id": meas_id,
                    "measurement_date": visit["visit_start_date"],
                    "measurement_datetime": None,
                    "measurement_time": None,
                    "measurement_type_concept_id": 44818702,  # Lab
                    "operator_concept_id": 0,
                    "value_as_number": rng.normal(100, 30) if meas_id != 3004410
                    else rng.uniform(4.0, 12.0),
                    "value_as_concept_id": 0,
                    "unit_concept_id": 0,
                    "range_low": None,
                    "range_high": None,
                    "provider_id": None,
                    "visit_occurrence_id": visit["visit_occurrence_id"],
                    "visit_detail_id": None,
                    "measurement_source_value": None,
                    "measurement_source_concept_id": 0,
                    "unit_source_value": None,
                    "unit_source_concept_id": 0,
                    "value_source_value": None,
                    "measurement_event_id": None,
                    "meas_event_field_concept_id": 0,
                })
                mid += 1

    return pd.DataFrame(rows)


def generate_procedures(
    patients: pd.DataFrame,
    visits: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:
    proc_ids = [46269806, 4034955]
    rows = []
    pid = 1
    for _, p in patients.iterrows():
        patient_visits = visits[visits["person_id"] == p["person_id"]]
        if patient_visits.empty:
            continue
        for _ in range(rng.integers(0, 3)):
            visit = patient_visits.sample(1, random_state=rng.bit_generator).iloc[0]
            rows.append({
                "procedure_occurrence_id": pid,
                "person_id": p["person_id"],
                "procedure_concept_id": rng.choice(proc_ids),
                "procedure_date": visit["visit_start_date"],
                "procedure_datetime": None,
                "procedure_end_date": None,
                "procedure_end_datetime": None,
                "procedure_type_concept_id": 38000275,  # EHR order
                "modifier_concept_id": 0,
                "quantity": None,
                "provider_id": None,
                "visit_occurrence_id": visit["visit_occurrence_id"],
                "visit_detail_id": None,
                "procedure_source_value": None,
                "procedure_source_concept_id": 0,
                "modifier_source_value": None,
            })
            pid += 1

    return pd.DataFrame(rows)


def generate_observations(
    patients: pd.DataFrame,
    visits: pd.DataFrame,
    rng: np.random.Generator,
) -> pd.DataFrame:
    rows = []
    oid = 1
    for _, p in patients.iterrows():
        patient_visits = visits[visits["person_id"] == p["person_id"]]
        for _, visit in patient_visits.iterrows():
            if rng.random() < 0.3:
                rows.append({
                    "observation_id": oid,
                    "person_id": p["person_id"],
                    "observation_concept_id": 0,
                    "observation_date": visit["visit_start_date"],
                    "observation_datetime": None,
                    "observation_type_concept_id": 38000280,  # EHR observation
                    "value_as_number": None,
                    "value_as_string": None,
                    "value_as_concept_id": 0,
                    "qualifier_concept_id": 0,
                    "unit_concept_id": 0,
                    "provider_id": None,
                    "visit_occurrence_id": visit["visit_occurrence_id"],
                    "visit_detail_id": None,
                    "observation_source_value": None,
                    "observation_source_concept_id": 0,
                    "unit_source_value": None,
                    "qualifier_source_value": None,
                    "observation_event_id": None,
                    "obs_event_field_concept_id": 0,
                    "value_as_datetime": None,
                })
                oid += 1

    return pd.DataFrame(rows)


def generate_death(patients: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    deaths = patients.sample(frac=0.05, random_state=rng.bit_generator).copy()
    base = date(2020, 1, 1)
    end = date(2023, 12, 31)
    deaths["death_date"] = [
        base + timedelta(days=int(d)) for d in rng.integers(0, (end - base).days, len(deaths))
    ]
    deaths["death_datetime"] = None
    deaths["death_type_concept_id"] = 38003569  # EHR record
    deaths["cause_concept_id"] = 0
    deaths["cause_source_value"] = None
    deaths["cause_source_concept_id"] = 0
    return deaths[["person_id", "death_date", "death_datetime",
                   "death_type_concept_id", "cause_concept_id",
                   "cause_source_value", "cause_source_concept_id"]]


def main() -> None:
    parser = argparse.ArgumentParser(description="Create minimal OMOP CDM DuckDB for benchmarks")
    parser.add_argument("--patients", type=int, default=200, help="Number of synthetic patients")
    parser.add_argument("--seed", type=int, default=64374, help="Random seed (OHDSI phone keypad)")
    parser.add_argument("--output", type=Path, default=DB_PATH, help="Output DuckDB path")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)

    print(f"Generating synthetic OMOP CDM with {args.patients} patients (seed={args.seed})")

    # ── Core tables ──
    patients = generate_patients(args.patients, rng)
    visits = generate_visits(patients, rng)
    conditions = generate_conditions(patients, visits, (1, 5), rng)
    drugs = generate_drug_exposures(patients, visits, (0, 4), rng)
    measurements = generate_measurements(patients, visits, rng)
    procedures = generate_procedures(patients, visits, rng)
    observations = generate_observations(patients, visits, rng)
    death = generate_death(patients, rng)
    concept = _concept_df()
    concept_ancestor = _concept_ancestor_df()

    # ── Write to DuckDB ──
    print(f"Writing to {args.output} ...")
    con = ibis.duckdb.connect(str(args.output))
    con.create_table("person", patients, overwrite=True)
    con.create_table("visit_occurrence", visits, overwrite=True)
    con.create_table("condition_occurrence", conditions, overwrite=True)
    con.create_table("drug_exposure", drugs, overwrite=True)
    con.create_table("measurement", measurements, overwrite=True)
    con.create_table("procedure_occurrence", procedures, overwrite=True)
    con.create_table("observation", observations, overwrite=True)
    con.create_table("death", death, overwrite=True)
    con.create_table("concept", concept, overwrite=True)
    con.create_table("concept_ancestor", concept_ancestor, overwrite=True)

    print(f"  patients:            {len(patients)}")
    print(f"  visit_occurrence:    {len(visits)}")
    print(f"  condition_occurrence:{len(conditions)}")
    print(f"  drug_exposure:       {len(drugs)}")
    print(f"  measurement:         {len(measurements)}")
    print(f"  procedure_occurrence:{len(procedures)}")
    print(f"  observation:         {len(observations)}")
    print(f"  death:               {len(death)}")
    print(f"  concept:             {len(concept)}")
    print(f"  concept_ancestor:    {len(concept_ancestor)}")
    con.disconnect()
    print("Done.")


if __name__ == "__main__":
    main()
