"""The 12 analysis queries Q1-Q12 (definitions in docs/analysis_queries.md), shared by every approach.

Each query is answered from "parts" per group:
    count   n                                   answer = n
    rate    num = patients with the outcome, n  answer = num / n
    mean    num = sum of clipped values, n      answer = num / n
The DP service adds noise to these parts; the utility tests compare answers with the true ones.

Groups always cover the whole public domain of the grouping column (for example all 10 age bands),
so a group that is empty in a sample is still answered (true count 0).
"""

import pandas as pd

# Public value lists (same as the validation rules in mongodb/load_data.py)
AGE_BANDS = [f"[{a}-{a + 10})" for a in range(0, 100, 10)]
RACES = ["AfricanAmerican", "Asian", "Caucasian", "Hispanic", "Other", "Unknown"]
GENDERS = ["Female", "Male"]
PAYER_CODES = ["BC", "CH", "CM", "CP", "DM", "FR", "HM", "MC", "MD", "MP", "OG", "OT",
               "PO", "SI", "SP", "UN", "Unknown", "WC"]
ADMISSION_TYPES = list(range(1, 9))
A1C_RESULTS = ["None", "Norm", ">7", ">8"]
DIAG_GROUPS = ["Circulatory", "Respiratory", "Digestive", "Diabetes", "Injury", "Musculoskeletal",
               "Genitourinary", "Neoplasms", "Other"]
READMITTED = ["NO", "<30", ">30"]

# One entry per query: type, grouping column(s), their domains, and what is counted or averaged
QUERIES = {
    "Q1":  {"type": "rate",  "by": [], "domains": [], "outcome": "readmit30"},
    "Q2":  {"type": "rate",  "by": ["age"], "domains": [AGE_BANDS], "outcome": "readmit30"},
    "Q3":  {"type": "count", "by": ["age"], "domains": [AGE_BANDS]},
    "Q4":  {"type": "count", "by": ["race", "gender"], "domains": [RACES, GENDERS]},
    "Q5":  {"type": "rate",  "by": ["admission_type_id"], "domains": [ADMISSION_TYPES], "outcome": "readmit30"},
    "Q6":  {"type": "count", "by": ["payer_code"], "domains": [PAYER_CODES]},
    "Q7":  {"type": "mean",  "by": ["age"], "domains": [AGE_BANDS], "column": "time_in_hospital", "bounds": (1, 14)},
    "Q8":  {"type": "mean",  "by": ["gender"], "domains": [GENDERS], "column": "num_medications", "bounds": (0, 100)},
    "Q9":  {"type": "rate",  "by": ["A1Cresult"], "domains": [A1C_RESULTS], "outcome": "readmit30"},
    "Q10": {"type": "count", "by": ["diag_group"], "domains": [DIAG_GROUPS]},
    "Q11": {"type": "rate",  "by": ["race"], "domains": [RACES], "outcome": "on_insulin"},
    "Q12": {"type": "mean",  "by": ["readmitted"], "domains": [READMITTED], "column": "number_inpatient", "bounds": (0, 20)},
}


def diag_group(code):
    """ICD-9 code -> one of 9 groups, as in Strack et al. (2014). V and E codes and missing codes are Other."""
    if not isinstance(code, str) or code[0] in "VE":
        return "Other"
    c = int(float(code))                      # "250.83" -> 250, "428" -> 428
    if c == 250:
        return "Diabetes"
    if 390 <= c <= 459 or c == 785:
        return "Circulatory"
    if 460 <= c <= 519 or c == 786:
        return "Respiratory"
    if 520 <= c <= 579 or c == 787:
        return "Digestive"
    if 800 <= c <= 999:
        return "Injury"
    if 710 <= c <= 739:
        return "Musculoskeletal"
    if 580 <= c <= 629 or c == 788:
        return "Genitourinary"
    if 140 <= c <= 239:
        return "Neoplasms"
    return "Other"


def add_helper_columns(df):
    """Columns the queries need: 30-day readmission flag, insulin flag, diagnosis group."""
    df = df.copy()
    df["readmit30"] = (df["readmitted"] == "<30").astype(int)
    df["on_insulin"] = (df["insulin"] != "No").astype(int)
    df["diag_group"] = df["diag_1"].map(diag_group)
    return df


def group_index(q):
    """All groups of a query as a pandas index (one group "all" for Q1)."""
    spec = QUERIES[q]
    if not spec["by"]:
        return pd.Index(["all"], name="group")
    if len(spec["by"]) == 1:
        return pd.Index(spec["domains"][0], name=spec["by"][0])
    return pd.MultiIndex.from_product(spec["domains"], names=spec["by"])


def true_parts(df, q):
    """Exact parts per group for one query on a data set that went through add_helper_columns."""
    spec = QUERIES[q]
    if spec["type"] == "rate":
        df = df.assign(value=df[spec["outcome"]])
    elif spec["type"] == "mean":
        low, high = spec["bounds"]
        df = df.assign(value=df[spec["column"]].clip(low, high))   # values limited to the public bounds
    by = spec["by"] or (lambda _: "all")           # Q1: every row in one group
    grouped = df.groupby(by)
    parts = pd.DataFrame({"n": grouped.size()})
    if spec["type"] != "count":
        parts["num"] = grouped["value"].sum()
    # Every group of the domain, with 0 where a group has no patients
    parts = parts.reindex(group_index(q), fill_value=0)
    if len(parts) != len(group_index(q)) or parts["n"].sum() != len(df):
        raise ValueError(f"{q}: some rows fall outside the query's groups")
    return parts


def answer(parts, q):
    """Turn parts into the query's answer per group (count, rate or mean)."""
    if QUERIES[q]["type"] == "count":
        return parts["n"].astype(float)
    return parts["num"] / parts["n"].where(parts["n"] > 0)   # rate or mean; empty group -> NaN


def group_label(index_value):
    """Readable group name for the CSV, for example "AfricanAmerican, Female"."""
    if isinstance(index_value, tuple):
        return ", ".join(str(v) for v in index_value)
    return str(index_value)
