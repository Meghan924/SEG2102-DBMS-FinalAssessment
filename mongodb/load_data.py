"""Load the cleaned data and the k-anonymous releases into MongoDB, with validation rules (Phase 3, Member B).

Creates in the database hospital_privacy (names from docs/access_matrix.md):
    patients_raw_{size}      cleaned data, all 49 columns             (3 collections)
    patients_k{k}_{size}     Mondrian releases, QI values as arrays    (15 collections)
size = 10k, 40k, full and k = 2, 5, 10, 25, 50.

Every collection is created with a $jsonSchema validator (validationLevel "strict", validationAction "error"),
so MongoDB itself refuses documents with wrong types, values outside the allowed set, missing fields or extra
fields. In the k-anonymous collections the extra-field rule also means encounter_id and patient_nbr can never
be stored there.

Collections are dropped and rebuilt on every run, so running it twice gives the same result.
Connects as the admin user (mongodb/connect.py, logins from .env). Before auth is switched on it
connects without a login.

Run from the repo root (after experiments/prepare_data.py and privacy/mondrian.py):
    .venv\\Scripts\\python.exe mongodb\\load_data.py
"""

import os
import time
from pathlib import Path

import pandas as pd
from pymongo.errors import WriteError

from connect import admin_db, no_login_db

K_VALUES = [2, 5, 10, 25, 50]
SIZES = {"10k": "sample_10k.csv", "40k": "sample_40k.csv", "full": "clean_full.csv"}

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

QIS = ["age", "race", "gender", "payer_code", "admission_type_id", "admission_source_id"]
INT_QIS = ["admission_type_id", "admission_source_id"]

# ---------------------------------------------------------------------------
# Allowed values. Codes and ranges come from the dataset's IDS_mapping.csv and
# the dataset paper (Strack et al. 2014); text values are the ones in the cleaned data.
# ---------------------------------------------------------------------------
AGE_BANDS = [f"[{a}-{a + 10})" for a in range(0, 100, 10)]
RACES = ["AfricanAmerican", "Asian", "Caucasian", "Hispanic", "Other", "Unknown"]
GENDERS = ["Female", "Male"]
PAYER_CODES = ["BC", "CH", "CM", "CP", "DM", "FR", "HM", "MC", "MD", "MP", "OG", "OT",
               "PO", "SI", "SP", "UN", "Unknown", "WC"]
MED_VALUES = ["No", "Steady", "Up", "Down"]
MEDICATIONS = ["metformin", "repaglinide", "nateglinide", "chlorpropamide", "glimepiride",
               "acetohexamide", "glipizide", "glyburide", "tolbutamide", "pioglitazone",
               "rosiglitazone", "acarbose", "miglitol", "troglitazone", "tolazamide", "examide",
               "citoglipton", "insulin", "glyburide-metformin", "glipizide-metformin",
               "glimepiride-pioglitazone", "metformin-rosiglitazone", "metformin-pioglitazone"]


def int_range(low, high=None):
    """Whole number from low to high (no upper limit if high is None)."""
    rule = {"bsonType": "int", "minimum": low}
    if high is not None:
        rule["maximum"] = high
    return rule


# Rules for the quasi-identifiers as single values (raw data)
QI_RULES = {
    "age": {"enum": AGE_BANDS},
    "race": {"enum": RACES},
    "gender": {"enum": GENDERS},
    "payer_code": {"enum": PAYER_CODES},
    "admission_type_id": int_range(1, 8),
    "admission_source_id": int_range(1, 26),
}

# Rules for every other column (the same in raw and k-anonymous data)
OTHER_RULES = {
    "discharge_disposition_id": int_range(1, 30),
    "time_in_hospital": int_range(1, 14),
    "medical_specialty": {"bsonType": ["string", "null"]},      # missing for about half the patients
    "num_lab_procedures": int_range(0),
    "num_procedures": int_range(0),
    "num_medications": int_range(0),
    "number_outpatient": int_range(0),
    "number_emergency": int_range(0),
    "number_inpatient": int_range(0),
    # ICD-9 codes: digits, or V/E followed by digits, with an optional decimal point; null if missing
    "diag_1": {"bsonType": ["string", "null"], "pattern": "^[0-9VE][0-9.]*$"},
    "diag_2": {"bsonType": ["string", "null"], "pattern": "^[0-9VE][0-9.]*$"},
    "diag_3": {"bsonType": ["string", "null"], "pattern": "^[0-9VE][0-9.]*$"},
    "number_diagnoses": int_range(1),
    "max_glu_serum": {"enum": ["None", "Norm", ">200", ">300"]},   # "None" = test not done
    "A1Cresult": {"enum": ["None", "Norm", ">7", ">8"]},
    **{med: {"enum": MED_VALUES} for med in MEDICATIONS},
    "change": {"enum": ["No", "Ch"]},
    "diabetesMed": {"enum": ["No", "Yes"]},
    "readmitted": {"enum": ["NO", "<30", ">30"]},
}


def make_schema(columns_rules):
    """$jsonSchema that requires exactly these columns (plus MongoDB's own _id) and nothing else."""
    return {"$jsonSchema": {
        "bsonType": "object",
        "required": list(columns_rules),
        "properties": {"_id": {"bsonType": "objectId"}, **columns_rules},
        "additionalProperties": False,      # extra fields are refused
    }}


def raw_schema():
    rules = {"encounter_id": int_range(1), "patient_nbr": int_range(1), **QI_RULES, **OTHER_RULES}
    return make_schema(rules)


def kanon_schema():
    """In the k-anonymous data each QI is a non-empty list of values allowed by the raw rule."""
    qi_sets = {col: {"bsonType": "array", "minItems": 1, "uniqueItems": True, "items": QI_RULES[col]}
               for col in QIS}
    rules = {"class_id": int_range(0), **qi_sets, **OTHER_RULES}
    return make_schema(rules)


def read_csv(path):
    """Same read settings as the raw file; diagnosis codes are kept as text (for example "250.83")."""
    return pd.read_csv(path, na_values="?", keep_default_na=False, low_memory=False,
                       dtype={"diag_1": str, "diag_2": str, "diag_3": str})


def to_documents(df):
    """DataFrame -> list of dicts with plain Python values; missing values become None (null)."""
    df = df.astype(object).where(df.notna(), None)
    return df.to_dict("records")


def split_sets(df):
    """k-anonymous files store a QI set as "a|b|c"; turn it into a list, with whole numbers for the ID codes."""
    df = df.copy()
    for col in QIS:
        parts = df[col].astype(str).str.split("|")
        df[col] = parts.map(lambda values: [int(v) for v in values]) if col in INT_QIS else parts
    return df


def load(db, name, df, schema):
    """Drop the collection, create it with the validator, insert every row, return (rows, seconds)."""
    db.drop_collection(name)
    db.create_collection(name, validator=schema, validationLevel="strict", validationAction="error")
    docs = to_documents(df)
    start = time.perf_counter()
    db[name].insert_many(docs)
    seconds = time.perf_counter() - start
    stored = db[name].count_documents({})
    if stored != len(df):
        raise RuntimeError(f"{name}: {stored} documents stored, {len(df)} expected")
    return stored, seconds


def check_validation(db):
    """Quick check that the validator works: a document with age "abc" must be refused (code 121)."""
    bad = db["patients_raw_10k"].find_one({}, {"_id": 0})
    bad["age"] = "abc"
    try:
        db["patients_raw_10k"].insert_one(bad)
    except WriteError as err:
        return f"refused, code {err.code}"
    db["patients_raw_10k"].delete_one({"age": "abc"})
    raise RuntimeError("validation check failed: a document with age 'abc' was accepted")


def main():
    # Use the admin login once it is in .env; before that (auth still off) connect without one
    db = admin_db() if os.getenv("MONGO_ADMIN_USER") else no_login_db()

    for size, file in SIZES.items():
        raw = read_csv(DATA / file)
        name = f"patients_raw_{size}"
        rows, secs = load(db, name, raw, raw_schema())
        print(f"{name:<18} {rows:>6} documents  {secs:5.2f}s")

        for k in K_VALUES:
            kanon = split_sets(read_csv(DATA / "kanon" / f"patients_k{k}_{size}.csv"))
            name = f"patients_k{k}_{size}"
            rows, secs = load(db, name, kanon, kanon_schema())
            print(f"{name:<18} {rows:>6} documents  {secs:5.2f}s")

    # Try to insert one bad document; the result printed comes from MongoDB's own reply
    print("Validation check, age 'abc' in patients_raw_10k:", check_validation(db))
    # Count the patient collections that are really in the database now (not a fixed number)
    in_db = [n for n in db.list_collection_names() if n.startswith("patients_")]
    print(f"Done: {len(in_db)} patient collections now in {db.name}")


if __name__ == "__main__":
    main()
