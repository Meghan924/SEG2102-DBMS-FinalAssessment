"""Utility tests: how close each approach's answers to Q1-Q12 are to the true answers (Phase 4, Member C).

True answers come from the raw cleaned data (privacy/queries.py). Approaches compared, at 10k, 40k and full size:
    masked   the masked view (identifiers removed, everything else unchanged)
    kanon    the Mondrian releases, k = 2, 5, 10, 25, 50. A generalised value is spread evenly over the values
             in its set (decision 16 Dec): a row with age [70-80)|[80-90) counts 1/2 in each band; with two
             grouping QIs (Q4) the weight is 1/(size of set 1 x size of set 2) per combination
    dp       the noisy answers in results/dp_answers_{size}.csv, epsilon 0.1-5, seeds 0-4
The tiered design answers each role from its own tier (clinician raw, analyst kanon, researcher dp), so its
utility is read from these rows for the chosen k and epsilon.

Error (docs/analysis_queries.md section 4): relative error |approx - true| / |true| per group, averaged over
the query's groups (mean_rel_error). A second measure, weighted_rel_error, averages the relative errors with each group
weighted by its number of patients, so a few tiny groups do not dominate (decision 16 Dec). For count queries
it equals total absolute error / total true count. Groups whose true answer is 0 are left out of the mean and reported on their own with the
absolute error. Groups with no patients in a sample (true rate or mean undefined) are left out.

Run from the repo root (after privacy/mondrian.py and privacy/dp_service.py):
    .venv\\Scripts\\python.exe experiments\\utility.py

Writes (aggregates only, no patient rows):
    results/true_answers.csv           true answer per size, query and group
    results/utility_group_errors.csv   answer and error per approach, setting, query and group
    results/utility_query_errors.csv   mean relative error per approach, setting and query
"""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "privacy"))
from queries import QUERIES, add_helper_columns, answer, group_index, group_label, true_parts   # noqa: E402

K_VALUES = [2, 5, 10, 25, 50]
SIZES = {"10k": "sample_10k.csv", "40k": "sample_40k.csv", "full": "clean_full.csv"}
QIS = ["age", "race", "gender", "payer_code", "admission_type_id", "admission_source_id"]
INT_QIS = ["admission_type_id", "admission_source_id"]
DATA = ROOT / "data"
RESULTS = ROOT / "results"


def read_csv(path):
    return pd.read_csv(path, na_values="?", keep_default_na=False, low_memory=False,
                       dtype={"diag_1": str, "diag_2": str, "diag_3": str})


def kanon_parts(release, q):
    """Parts per group for one query on a k-anonymous release, spreading each set evenly."""
    spec = QUERIES[q]
    df = release.assign(weight=1.0)
    for col in spec["by"]:
        if col in QIS:
            values = df[col].astype(str).str.split("|")
            df = df.assign(**{col: values, "weight": df["weight"] / values.map(len)}).explode(col)
            if col in INT_QIS:
                df[col] = df[col].astype(int)
    if spec["type"] == "rate":
        df = df.assign(value=df[spec["outcome"]] * df["weight"])
    elif spec["type"] == "mean":
        low, high = spec["bounds"]
        df = df.assign(value=df[spec["column"]].clip(low, high) * df["weight"])
    by = spec["by"] or (lambda _: "all")
    grouped = df.groupby(by)
    parts = pd.DataFrame({"n": grouped["weight"].sum()})
    if spec["type"] != "count":
        parts["num"] = grouped["value"].sum()
    return parts.reindex(group_index(q), fill_value=0.0)      # every group of the domain


def as_series(values, q):
    """Answers indexed by readable group label."""
    values = values.copy()
    values.index = [group_label(g) for g in values.index]
    return values


def score(true, approx, patients, labels):
    """Group-level rows with errors; true == 0 gets absolute error, undefined true is skipped."""
    rows = []
    for group in true.index:
        t, a = true[group], approx[group]
        if pd.isna(t):
            continue                                   # no patients in this group in this sample
        if pd.isna(a):
            raise ValueError(f"{labels}: no answer for group {group}")
        rel = abs(a - t) / abs(t) if t != 0 else np.nan
        rows.append({**labels, "group": group, "patients": int(patients[group]), "true": t, "answer": a,
                     "abs_error": abs(a - t), "rel_error": rel, "true_is_zero": t == 0})
    return rows


def main():
    true_rows, group_rows = [], []
    for size, file in SIZES.items():
        raw = add_helper_columns(read_csv(DATA / file))
        truth = {q: as_series(answer(true_parts(raw, q), q), q) for q in QUERIES}
        patients = {q: as_series(true_parts(raw, q)["n"], q) for q in QUERIES}   # true patients per group
        for q, values in truth.items():
            true_rows += [{"size": size, "query": q, "group": g, "patients": int(patients[q][g]), "true": v}
                          for g, v in values.items()]

        # Masked view: identifiers removed, all other columns unchanged
        masked = raw.drop(columns=["encounter_id", "patient_nbr"])
        for q in QUERIES:
            approx = as_series(answer(true_parts(masked, q), q), q)
            group_rows += score(truth[q], approx, patients[q], {"size": size, "approach": "masked", "k": None,
                                                   "epsilon": None, "seed": None, "query": q})

        # k-anonymity with even spreading
        for k in K_VALUES:
            release = add_helper_columns(read_csv(DATA / "kanon" / f"patients_k{k}_{size}.csv"))
            for q in QUERIES:
                approx = as_series(answer(kanon_parts(release, q), q), q)
                group_rows += score(truth[q], approx, patients[q], {"size": size, "approach": "kanon", "k": k,
                                                       "epsilon": None, "seed": None, "query": q})

        # Differential privacy: the published noisy answers
        dp = pd.read_csv(RESULTS / f"dp_answers_{size}.csv", dtype={"group": str}, keep_default_na=False)
        for (epsilon, seed, q), run in dp.groupby(["epsilon", "seed", "query"]):
            approx = run.set_index("group")["answer"]
            group_rows += score(truth[q], approx, patients[q], {"size": size, "approach": "dp", "k": None,
                                                   "epsilon": epsilon, "seed": seed, "query": q})
        print(f"{size}: scored masked, 5 k-anonymous releases and 25 DP runs")

    groups = pd.DataFrame(group_rows)
    keys = ["size", "approach", "k", "epsilon", "seed", "query"]
    # Size-weighted error (decision 16 Dec): relative error averaged with each group weighted by its number of
    # patients, so large groups count more; zero groups stay out of both measures.
    # For count queries this equals total absolute error / total true count.
    nonzero = ~groups["true_is_zero"]
    groups["_abs_nz"] = (groups["rel_error"] * groups["patients"]).where(nonzero, 0.0)
    groups["_true_nz"] = groups["patients"].where(nonzero, 0)
    queries = (groups.groupby(keys, dropna=False)
               .agg(mean_rel_error=("rel_error", "mean"),
                    _abs=("_abs_nz", "sum"), _true=("_true_nz", "sum"),
                    groups_scored=("rel_error", "count"),
                    zero_groups=("true_is_zero", "sum"))
               .reset_index())
    queries.insert(queries.columns.get_loc("_abs"), "weighted_rel_error", queries["_abs"] / queries["_true"])
    queries = queries.drop(columns=["_abs", "_true"])
    groups = groups.drop(columns=["_abs_nz", "_true_nz"])
    pd.DataFrame(true_rows).to_csv(RESULTS / "true_answers.csv", index=False)
    groups.to_csv(RESULTS / "utility_group_errors.csv", index=False)
    queries.to_csv(RESULTS / "utility_query_errors.csv", index=False)

    # Short summary: median over the 12 queries of the mean relative error (DP: averaged over seeds first)
    summary = (queries.groupby(["size", "approach", "k", "epsilon", "query"], dropna=False)["mean_rel_error"].mean()
               .groupby(["size", "approach", "k", "epsilon"], dropna=False).median())
    for (size, approach, k, epsilon), value in summary.items():
        setting = f"k={k:g}" if approach == "kanon" else f"eps={epsilon:g}" if approach == "dp" else ""
        print(f"{size:>4} {approach:<6} {setting:<8} median query error {value:.4f}")
    print("Saved results/true_answers.csv, utility_group_errors.csv, utility_query_errors.csv")


if __name__ == "__main__":
    main()
