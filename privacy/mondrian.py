"""k-anonymity with the Mondrian algorithm (Phase 4, Member C).

Strict multidimensional Mondrian (LeFevre, DeWitt and Ramakrishnan, ICDE 2006):
  1. Start with all patients in one group.
  2. Pick the quasi-identifier (QI) with the widest spread in that group.
  3. Split the group at the median of that QI if both halves keep at least k patients.
  4. Repeat on each half until no QI can be split. Nothing is suppressed.

Every QI is given a fixed order (chosen without looking at the data, see QI_ORDER). A finished group
replaces each QI value with all values from its lowest to its highest in that order, joined by "|",
for example age "[40-50)|[50-60)".

Run from the repo root:
    .venv\\Scripts\\python.exe privacy\\mondrian.py

Reads  data/clean_full.csv, data/sample_10k.csv, data/sample_40k.csv  (from experiments/prepare_data.py)
Writes data/kanon/patients_k{k}_{size}.csv   (patient rows: data/ is gitignored, never committed)
       results/kanon_summary.csv             (counts and timings only, committed)
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

K_VALUES = [2, 5, 10, 25, 50]
SIZES = {"10k": "sample_10k.csv", "40k": "sample_40k.csv", "full": "clean_full.csv"}

QIS = ["age", "race", "gender", "payer_code", "admission_type_id", "admission_source_id"]
DIRECT_IDS = ["encounter_id", "patient_nbr"]

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT_DATA = DATA / "kanon"
RESULTS = ROOT / "results"


def read_csv(path):
    """Same read settings as the raw file: "?" is missing, the word "None" stays a value."""
    return pd.read_csv(path, na_values="?", keep_default_na=False, low_memory=False)


def age_start(band):
    """'[40-50)' -> 40, so age bands sort by age and not as text."""
    return int(band.strip("[)").split("-")[0])


def qi_order(df):
    """Fixed order of the values of each QI. Mondrian splits along this order."""
    order = {}
    for col in QIS:
        values = df[col].unique().tolist()
        if col == "age":
            order[col] = sorted(values, key=age_start)          # by age band
        elif col in ("admission_type_id", "admission_source_id"):
            order[col] = sorted(values, key=int)                # by code number
        else:
            order[col] = sorted(values, key=str)                # race, gender, payer_code: alphabetical
    return order


def mondrian(codes, domain_sizes, k):
    """Split rows into groups of at least k.

    codes:        array (rows x QIs) of each value's position in its QI order
    domain_sizes: number of distinct values per QI, used to compare spreads
    Returns a list of index arrays, one per group.
    """
    finished = []
    todo = [np.arange(len(codes))]          # start with one group holding every row
    while todo:
        rows = todo.pop()
        part = codes[rows]
        # Spread of each QI in this group = distinct values / all values of that QI
        spread = np.array([len(np.unique(part[:, j])) for j in range(part.shape[1])]) / domain_sizes
        split_done = False
        for j in np.argsort(-spread):        # try the widest QI first
            col = part[:, j]
            if col.min() == col.max():
                continue                      # only one value left in this QI: nothing to split
            median = np.sort(col)[(len(col) - 1) // 2]
            left = col <= median
            if left.all():                    # median is the top value: put it on the right instead
                left = col < median
            if left.sum() >= k and (~left).sum() >= k:
                todo.append(rows[left])
                todo.append(rows[~left])
                split_done = True
                break
        if not split_done:
            finished.append(rows)            # no allowed split: this is a final group
    return finished


def anonymise(df, k):
    """Return the k-anonymous release of df and the information loss score."""
    order = qi_order(df)
    position = {col: {v: i for i, v in enumerate(order[col])} for col in QIS}
    codes = np.column_stack([df[col].map(position[col]).to_numpy() for col in QIS])
    domain_sizes = np.array([len(order[col]) for col in QIS])

    groups = mondrian(codes, domain_sizes, k)

    # Fill whole columns at once (much faster than writing group by group into the DataFrame)
    class_ids = np.zeros(len(df), dtype=int)
    labels = {col: np.empty(len(df), dtype=object) for col in QIS}
    loss = np.zeros(len(df))
    for class_id, rows in enumerate(groups):
        class_ids[rows] = class_id
        for j, col in enumerate(QIS):
            lo, hi = codes[rows, j].min(), codes[rows, j].max()
            # The group's value is every value from its lowest to its highest in the fixed order
            labels[col][rows] = "|".join(str(v) for v in order[col][lo:hi + 1])
            # Information loss: 0 if one value is kept, 1 if the whole domain is shown
            if domain_sizes[j] > 1:
                loss[rows] += (hi - lo) / (domain_sizes[j] - 1)
    info_loss = loss.mean() / len(QIS)

    out = df.drop(columns=DIRECT_IDS).reset_index(drop=True)
    for col in QIS:
        out[col] = labels[col]
    out.insert(0, "class_id", class_ids)
    # Sort by group so the row order gives no hint of the original order
    out = out.sort_values("class_id", kind="stable").reset_index(drop=True)
    return out, info_loss


def check_k(release, k):
    """Every combination of generalised QI values must be shared by at least k rows."""
    smallest = release.groupby(QIS).size().min()
    if smallest < k:
        raise ValueError(f"k-anonymity broken: a group has {smallest} rows, needs {k}")
    return int(smallest)


def main():
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    summary = []
    for size, file in SIZES.items():
        df = read_csv(DATA / file)
        for k in K_VALUES:
            start = time.perf_counter()
            release, info_loss = anonymise(df, k)
            build_seconds = time.perf_counter() - start
            smallest = check_k(release, k)
            class_sizes = release.groupby("class_id").size()
            release.to_csv(OUT_DATA / f"patients_k{k}_{size}.csv", index=False, na_rep="?")
            summary.append({
                "size": size, "rows": len(release), "k": k,
                "classes": len(class_sizes), "smallest_class": smallest,
                "mean_class": round(class_sizes.mean(), 2),
                "info_loss": round(info_loss, 4),
                "build_seconds": round(build_seconds, 3),
            })
            print(f"{size:>4}  k={k:<2}  classes={len(class_sizes):>5}  smallest={smallest:>3}  "
                  f"info_loss={info_loss:.4f}  time={build_seconds:.2f}s")
    pd.DataFrame(summary).to_csv(RESULTS / "kanon_summary.csv", index=False)
    print("Saved 15 files to data/kanon/ and results/kanon_summary.csv")


if __name__ == "__main__":
    main()
