"""Data preparation and sampling (Phase 3, Member B).

Reads the raw UCI file, applies the cleaning rules from docs/data_notes.md and writes three data sets
to data/ for every later step (Mondrian, MongoDB and MySQL loaders, experiments):

    data/clean_full.csv   all 71,515 cleaned patients
    data/sample_10k.csv   10,000 patients drawn with seed 42
    data/sample_40k.csv   40,000 patients drawn with seed 42

The cleaning and sampling are the same as in notebooks/02_uniqueness_check.ipynb, so the samples here
are the ones behind the uniqueness figures in results/uniqueness_by_size.csv.

The output files hold patient rows. data/ is gitignored, so they are never committed.

Run from the repo root:
    .venv\\Scripts\\python.exe experiments\\prepare_data.py
"""

from pathlib import Path

import pandas as pd

SEED = 42  # fixed seed so the samples are the same on every run
SAMPLE_SIZES = {"sample_10k": 10_000, "sample_40k": 40_000}

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW_FILE = DATA / "diabetic_data.csv"

# The six quasi-identifiers from docs/analysis_queries.md, used only for the check at the end
QIS = ["age", "race", "gender", "payer_code", "admission_type_id", "admission_source_id"]


def read_csv(path):
    """Read a data file. "?" means missing; keep_default_na=False keeps the word "None" as a value."""
    return pd.read_csv(path, na_values="?", keep_default_na=False, low_memory=False)


def clean(raw):
    """Apply the cleaning rules from docs/data_notes.md and return the cleaned patients."""
    # One encounter per patient: keep the lowest encounter_id (101,766 encounters -> 71,518 patients)
    df = raw.sort_values("encounter_id").drop_duplicates("patient_nbr", keep="first")
    print(f"After one encounter per patient: {len(df):,}")

    # weight is about 97% missing
    df = df.drop(columns=["weight"])

    # Keep only Male and Female (drops 3 "Unknown/Invalid" rows -> 71,515 patients)
    df = df[df["gender"].isin(["Male", "Female"])].copy()
    print(f"After keeping Male and Female:   {len(df):,}")

    # Missing race and payer_code become their own group
    df["race"] = df["race"].fillna("Unknown")
    df["payer_code"] = df["payer_code"].fillna("Unknown")
    return df


def make_samples(df):
    """Return the full set and the two samples, keyed by output file name."""
    sets = {"clean_full": df}
    for name, size in SAMPLE_SIZES.items():
        sets[name] = df.sample(n=size, random_state=SEED)  # same call as the uniqueness notebook
    return sets


def pct_unique(df):
    """Share of patients who are alone in their group on the six QIs (should match results/uniqueness_by_size.csv)."""
    class_size = df.groupby(QIS)[QIS[0]].transform("size")
    return round((class_size == 1).mean() * 100, 2)


def main():
    raw = read_csv(RAW_FILE)
    print(f"Encounters in raw file:          {len(raw):,}")
    df = clean(raw)

    for name, data in make_samples(df).items():
        # Write missing values back as "?" so every file is read the same way as the raw file
        data.to_csv(DATA / f"{name}.csv", index=False, na_rep="?")
        print(f"Saved data/{name}.csv: {len(data):,} patients, {pct_unique(data)}% unique on the six QIs")


if __name__ == "__main__":
    main()
