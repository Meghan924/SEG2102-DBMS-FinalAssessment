"""Report tables, built from the committed results files (Member C).

Each CSV is laid out like the table in the report, with numbers rounded the way the report shows them, so they can
be copied into Word (open in Excel, copy, paste). Nothing is typed in by hand: test wording comes from the test plan
in docs/access_matrix.md, every number from results/. The only fixed values are the chosen setting.

    table_access_tests.csv     Table A (O3)  docs/access_matrix.md section 5, results/access_tests.csv
    table_tiered_summary.csv   Table B       results/linkage_attack.csv, utility_query_errors.csv, query_latency.csv

Run from the repo root:
    .venv\\Scripts\\python.exe experiments\\tables.py
"""

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CHOSEN_K = 10            # analyst tier
CHOSEN_EPSILON = 1.0     # researcher tier, total for the 12 queries
MAIN, SMALL = "full", "10k"   # full size shown first, the 10,000-patient sample in brackets


# ------------------------------------------------------------------ Table A: access-control tests
def test_plan():
    """Test, user and action columns of the T01-T18 table in docs/access_matrix.md (backticks removed)."""
    rows = []
    for line in (ROOT / "docs" / "access_matrix.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and re.fullmatch(r"T\d\d", cells[0]):
            rows.append({"Test": cells[0], "User": cells[1], "Action": cells[2].replace("`", "")})
    return pd.DataFrame(rows)


def readable(actual):
    """'refused 13 / refused 13' -> 'refused (13) x2'; 'allowed / refused 13' -> 'allowed, then refused (13)'."""
    parts = [re.sub(r"refused (-?\d+)", r"refused (\1)", p) for p in actual.split(" / ")]
    if len(parts) > 1 and len(set(parts)) == 1:
        return f"{parts[0]} x{len(parts)}"
    return ", then ".join(parts)


def access_table():
    tests = pd.read_csv(RESULTS / "access_tests.csv")
    table = test_plan()
    for dbms, name in (("mongodb", "MongoDB"), ("mysql", "MySQL")):
        part = tests[tests["dbms"] == dbms].set_index("test")
        table[name] = table["Test"].map(lambda t: readable(part.loc[t, "actual"]) if t in part.index else "not run")
        table[f"{name} pass"] = table["Test"].map(lambda t: ("yes" if part.loc[t, "passed"] else "NO")
                                                  if t in part.index else "-")
    totals = {"Test": "Total", "User": "", "Action": ""}
    for dbms, name in (("mongodb", "MongoDB"), ("mysql", "MySQL")):
        part = tests[tests["dbms"] == dbms]
        totals[name] = f"{part['passed'].sum()} of {len(part)} passed"
        totals[f"{name} pass"] = ""
    return pd.concat([table, pd.DataFrame([totals])], ignore_index=True)


# ------------------------------------------------------------------ Table B: tiered design at the chosen setting
def pair(values, fmt):
    """'full (10k)' text, for example '1.75 (3.97)'."""
    return f"{values[MAIN]:{fmt}} ({values[SMALL]:{fmt}})"


def tiered_table():
    link = pd.read_csv(RESULTS / "linkage_attack.csv")
    util = pd.read_csv(RESULTS / "utility_query_errors.csv")
    lat = pd.read_csv(RESULTS / "query_latency.csv")

    def linkage(release, column):
        return link[link["release"] == release].set_index("size")[column]

    def error(approach, k=None, epsilon=None):
        part = util[util["approach"] == approach]
        if k is not None:
            part = part[part["k"] == k]
        if epsilon is not None:                       # mean over the 5 seeds of the 12-query mean
            part = part[part["epsilon"] == epsilon]
            return part.groupby(["size", "seed"])["weighted_rel_error"].mean().groupby("size").mean() * 100
        return part.groupby("size")["weighted_rel_error"].mean() * 100

    def latency(dbms, approach, k=None):
        part = lat[(lat["dbms"] == dbms) & (lat["approach"] == approach)]
        if k is not None:
            part = part[part["k"] == k]
        return part.groupby("size")["median_ms"].median()

    tiers = [
        ("clinician", "raw data", "raw", None, None, None),
        ("analyst", f"k-anonymous, k = {CHOSEN_K}", "kanon", CHOSEN_K, None, f"k{CHOSEN_K}"),
        ("researcher", f"DP answers, ε = {CHOSEN_EPSILON:g}", "dp", None, CHOSEN_EPSILON, None),
        ("(comparison, no role)", "masked view", "masked", None, None, "masked"),
    ]
    rows = []
    for role, release, approach, k, epsilon, link_name in tiers:
        if approach == "raw":
            risk = disclosure = "IDs shown (authorised)"
            err = "0 (exact)"
        elif approach == "dp":
            risk = disclosure = "no rows released"
            err = pair(error("dp", epsilon=epsilon), ".1f")
        else:
            risk = pair(linkage(link_name, "expected_success_pct"), ".2f")
            disclosure = pair(linkage(link_name, "attribute_disclosure_pct"), ".1f")
            values = error(approach, k=k)
            err = "0 (exact)" if values.abs().max() == 0 else pair(values, ".1f")
        rows.append({"Role": role, "Release": release,
                     "Expected linkage success (%)": risk,
                     "Attribute disclosure (%)": disclosure,
                     "Weighted query error (%)": err,
                     "MongoDB latency (ms)": pair(latency("mongodb", approach, k), ".1f"),
                     "MySQL latency (ms)": pair(latency("mysql", approach, k), ".1f")})
    return pd.DataFrame(rows)


def main():
    sys.stdout.reconfigure(errors="replace")   # if output goes to a file that cannot store ε, write ? instead of stopping
    a = access_table()
    a.to_csv(RESULTS / "table_access_tests.csv", index=False, encoding="utf-8-sig")   # utf-8-sig: Excel shows ε
    b = tiered_table()
    b.to_csv(RESULTS / "table_tiered_summary.csv", index=False, encoding="utf-8-sig")
    with pd.option_context("display.width", 250, "display.max_colwidth", 60):
        print("Table A (results/table_access_tests.csv)")
        print(a.drop(columns="Action").to_string(index=False))
        print(f"\nTable B (results/table_tiered_summary.csv): {MAIN} size, {SMALL} in brackets")
        print(b.to_string(index=False))


if __name__ == "__main__":
    main()
