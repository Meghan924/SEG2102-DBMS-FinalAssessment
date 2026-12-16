"""Linkage attack on every release that publishes rows (Phase 4, Member C).

Attacker model (decision 16 Dec): the attacker knows the six quasi-identifiers (QIs) of 1,000 target patients
and knows they are in the release. For each target the attacker finds the rows that could be that patient:
a row matches when each of the target's QI values is inside the row's value set (a masked row's set is just
its own value).

Measures per release, averaged over the 1,000 targets (m = number of matching rows, always >= 1):
    expected_success_pct      mean of 1/m: chance an attacker who picks one match at random is right (main measure)
    exact_hit_pct             share of targets with m = 1: found for certain
    attribute_disclosure_pct  share of targets whose matching rows all have the same readmitted value, so the
                              attacker learns it without knowing which row is the target

Releases attacked, at 10k, 40k and full size:
    masked   the masked view: identifiers removed, QIs unchanged (same QIs as the raw data)
    k{k}     the Mondrian releases in data/kanon/, k = 2, 5, 10, 25, 50 (the analyst tier uses one of these)
Differential privacy publishes no rows, so it cannot be attacked this way; its protection is set by epsilon.

Run from the repo root (after experiments/prepare_data.py and privacy/mondrian.py):
    .venv\\Scripts\\python.exe experiments\\linkage_attack.py

Writes results/linkage_attack.csv (percentages over the targets only; no patient rows).
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 7
TARGETS = 1000
K_VALUES = [2, 5, 10, 25, 50]
SIZES = {"10k": "sample_10k.csv", "40k": "sample_40k.csv", "full": "clean_full.csv"}
QIS = ["age", "race", "gender", "payer_code", "admission_type_id", "admission_source_id"]
SENSITIVE = "readmitted"

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"


def read_csv(path):
    """Same read settings as the raw file; QI values are read as text so they compare with the release's sets."""
    return pd.read_csv(path, na_values="?", keep_default_na=False, low_memory=False,
                       dtype={col: str for col in QIS})


def release_classes(release):
    """Group the release's rows by their QI value sets.

    Rows with identical sets look the same to the attacker, so they are handled together.
    Returns a table with one row per group: the sets (as Python sets), the group size and the
    count of each readmitted value.
    """
    groups = release.groupby(QIS)
    classes = groups.size().rename("size").reset_index()
    counts = groups[SENSITIVE].value_counts().unstack(fill_value=0)
    classes = classes.merge(counts, left_on=QIS, right_index=True)
    for col in QIS:
        classes[col] = classes[col].map(lambda label: set(label.split("|")))
    return classes


def attack(targets, classes):
    """Match every target against every group; return the three measures in percent."""
    # matches[t, c] is True when target t fits group c on all six QIs
    matches = np.ones((len(targets), len(classes)), dtype=bool)
    for col in QIS:
        target_values = targets[col].to_numpy()
        for c, value_set in enumerate(classes[col]):
            matches[:, c] &= np.isin(target_values, list(value_set))
    sizes = classes["size"].to_numpy()
    m = matches @ sizes                                   # matching rows per target
    if (m < 1).any():
        raise ValueError("a target matched no row, but every target is in the release")

    # Attribute disclosure: the matching rows of a target all share one readmitted value
    value_counts = classes[[v for v in ["NO", "<30", ">30"] if v in classes]].to_numpy()
    matched_counts = matches @ value_counts               # rows per readmitted value among the matches
    disclosed = (matched_counts == m[:, None]).any(axis=1)

    return {
        "mean_matches": round(float(m.mean()), 2),
        "median_matches": float(np.median(m)),
        "expected_success_pct": round(float((1 / m).mean() * 100), 2),
        "exact_hit_pct": round(float((m == 1).mean() * 100), 2),
        "attribute_disclosure_pct": round(float(disclosed.mean() * 100), 2),
    }


def main():
    rows = []
    for size, file in SIZES.items():
        data = read_csv(DATA / file)
        targets = data.sample(n=TARGETS, random_state=SEED)[QIS]
        releases = {"masked": data}    # the masked view keeps the raw QIs and readmitted
        for k in K_VALUES:
            releases[f"k{k}"] = read_csv(DATA / "kanon" / f"patients_k{k}_{size}.csv")
        for name, release in releases.items():
            start = time.perf_counter()
            result = attack(targets, release_classes(release))
            seconds = time.perf_counter() - start
            rows.append({"size": size, "release": name, "k": int(name[1:]) if name != "masked" else 1,
                         "targets": TARGETS, **result, "attack_seconds": round(seconds, 3)})
            print(f"{size:>4} {name:<7} expected success {result['expected_success_pct']:6.2f}%  "
                  f"exact hit {result['exact_hit_pct']:6.2f}%  "
                  f"attribute disclosure {result['attribute_disclosure_pct']:6.2f}%")
    pd.DataFrame(rows).to_csv(RESULTS / "linkage_attack.csv", index=False)
    print("Saved results/linkage_attack.csv")


if __name__ == "__main__":
    main()
