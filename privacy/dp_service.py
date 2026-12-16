"""Differential privacy answers to Q1-Q12 with the Laplace mechanism (Phase 4, Member C).

The admin runs this once (decision 16 Dec, docs/access_matrix.md section 4). The researcher only ever sees
the noisy answers, never patient rows.

Privacy budget (decision 16 Dec): epsilon is the TOTAL for the whole release of 12 answers.
    each query gets          epsilon / 12
    count query              n + Laplace(1 / share)
    rate query (Q1,2,5,9,11) noisy num / noisy n, each half of the share; num and n both change by at most 1
    mean query (Q7,8,12)     noisy clipped sum / noisy n, each half of the share; the sum changes by at most
                             the upper bound (14, 100 or 20)
Groups inside one query do not overlap, so each group uses the query's full share.
After the noise: counts >= 0, denominators >= 1, rates in [0, 1], means inside their bounds
(post-processing, which does not weaken the guarantee).

Run from the repo root:
    .venv\\Scripts\\python.exe privacy\\dp_service.py

Reads  data/clean_full.csv, data/sample_10k.csv, data/sample_40k.csv
Writes results/dp_answers_{size}.csv   noisy answers only (query, group, epsilon, seed, answer)
       results/dp_summary.csv          time to build each release
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from queries import QUERIES, add_helper_columns, answer, group_label, true_parts

EPSILONS = [0.1, 0.5, 1, 2, 5]
SEEDS = [0, 1, 2, 3, 4]
SIZES = {"10k": "sample_10k.csv", "40k": "sample_40k.csv", "full": "clean_full.csv"}

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"


def read_csv(path):
    return pd.read_csv(path, na_values="?", keep_default_na=False, low_memory=False,
                       dtype={"diag_1": str, "diag_2": str, "diag_3": str})


def laplace(rng, scale, size):
    """Laplace noise with mean 0 and the given scale."""
    return rng.laplace(0.0, scale, size)


def noisy_query(parts, q, share, rng):
    """Noisy answers for one query, given its exact parts and its share of epsilon."""
    spec = QUERIES[q]
    groups = len(parts)
    if spec["type"] == "count":
        noisy = parts["n"] + laplace(rng, 1 / share, groups)
        return noisy.clip(lower=0)
    half = share / 2
    noisy_n = (parts["n"] + laplace(rng, 1 / half, groups)).clip(lower=1)
    if spec["type"] == "rate":
        noisy_num = parts["num"] + laplace(rng, 1 / half, groups)
        return (noisy_num / noisy_n).clip(0, 1)
    low, high = spec["bounds"]
    sensitivity = max(abs(low), abs(high))
    noisy_sum = parts["num"] + laplace(rng, sensitivity / half, groups)
    return (noisy_sum / noisy_n).clip(low, high)


def release(all_parts, epsilon, seed):
    """One full DP release: all 12 queries for one epsilon and seed."""
    rng = np.random.default_rng(seed)
    share = epsilon / len(QUERIES)
    rows = []
    for q, parts in all_parts.items():
        for group, value in noisy_query(parts, q, share, rng).items():
            rows.append({"query": q, "group": group_label(group), "epsilon": epsilon,
                         "seed": seed, "answer": round(float(value), 6)})
    return rows


def main():
    summary = []
    for size, file in SIZES.items():
        df = add_helper_columns(read_csv(DATA / file))
        # The exact parts are computed once per size; only the noise changes between runs
        all_parts = {q: true_parts(df, q) for q in QUERIES}
        rows = []
        for epsilon in EPSILONS:
            for seed in SEEDS:
                start = time.perf_counter()
                rows += release(all_parts, epsilon, seed)
                summary.append({"size": size, "epsilon": epsilon, "seed": seed,
                                "build_seconds": round(time.perf_counter() - start, 4)})
        out = pd.DataFrame(rows)
        out.to_csv(RESULTS / f"dp_answers_{size}.csv", index=False)
        groups = out[(out.epsilon == EPSILONS[0]) & (out.seed == SEEDS[0])].shape[0]
        print(f"{size:>4}: {groups} groups x {len(EPSILONS)} epsilons x {len(SEEDS)} seeds = {len(out)} answers"
              f" -> results/dp_answers_{size}.csv")
    pd.DataFrame(summary).to_csv(RESULTS / "dp_summary.csv", index=False)
    print("Saved results/dp_summary.csv")


if __name__ == "__main__":
    main()
