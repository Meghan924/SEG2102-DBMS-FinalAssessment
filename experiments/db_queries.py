"""Q1-Q12 written as MongoDB pipelines and MySQL SELECTs (Phase 4, Member C).

Built from the query definitions in privacy/queries.py, so both databases answer exactly the same questions:
    raw / masked   group the rows and add up n (patients) and num (outcome count or clipped sum)
    k-anonymous    unwind the QI arrays the query groups by; each row counts 1 / (size of its sets),
                   the even spreading decided on 16 Dec
    dp             read the stored noisy answers from dp_answers
Every function returns {group label: answer}, with labels written like privacy/queries.group_label
(for example "AfricanAmerican, Female", "1", "all"). The benchmark compares them with the Python results.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "privacy"))
from queries import QUERIES   # noqa: E402

QIS = ["age", "race", "gender", "payer_code", "admission_type_id", "admission_source_id"]
INT_QIS = ["admission_type_id", "admission_source_id"]

# ICD-9 groups of Strack et al. (2014), same as privacy/queries.diag_group (checked by the Q10 answers)
DIAG_RULES = [
    ("Diabetes", [(250, 250)]),
    ("Circulatory", [(390, 459), (785, 785)]),
    ("Respiratory", [(460, 519), (786, 786)]),
    ("Digestive", [(520, 579), (787, 787)]),
    ("Injury", [(800, 999)]),
    ("Musculoskeletal", [(710, 739)]),
    ("Genitourinary", [(580, 629), (788, 788)]),
    ("Neoplasms", [(140, 239)]),
]


def label(parts):
    """Group label from the grouping values, as in privacy/queries.group_label."""
    if not parts:
        return "all"
    return ", ".join(str(int(p)) if isinstance(p, float) and p.is_integer() else str(p) for p in parts)


def to_answers(rows, q):
    """rows: (group parts, n, num) -> {label: answer}; count -> n, rate and mean -> num / n."""
    out = {}
    for parts, n, num in rows:
        n = float(n)
        if n == 0:
            continue
        out[label(parts)] = n if QUERIES[q]["type"] == "count" else float(num) / n
    return out


# ------------------------------------------------------------------ MongoDB
def mongo_diag_group():
    code = {"$convert": {"input": "$diag_1", "to": "double", "onError": None, "onNull": None}}
    branches = []
    for name, ranges in DIAG_RULES:
        tests = [{"$and": [{"$gte": ["$$c", low]}, {"$lte": ["$$c", high]}]} for low, high in ranges]
        branches.append({"case": {"$or": tests}, "then": name})
    return {"$let": {"vars": {"c": {"$floor": code}}, "in": {"$cond": [
        {"$eq": ["$$c", None]}, "Other",                    # missing, V and E codes do not convert
        {"$switch": {"branches": branches, "default": "Other"}}]}}}


def mongo_value(q):
    """What num adds up per row: the outcome flag (rate) or the clipped value (mean)."""
    spec = QUERIES[q]
    if spec["type"] == "rate":
        if spec["outcome"] == "readmit30":
            return {"$cond": [{"$eq": ["$readmitted", "<30"]}, 1, 0]}
        return {"$cond": [{"$ne": ["$insulin", "No"]}, 1, 0]}
    if spec["type"] == "mean":
        low, high = spec["bounds"]
        return {"$min": [{"$max": [f"${spec['column']}", low]}, high]}
    return 0


def mongo_key(q):
    spec = QUERIES[q]
    key = {col: (mongo_diag_group() if col == "diag_group" else f"${col}") for col in spec["by"]}
    return key or None


def mongo_rows(cursor, q):
    by = QUERIES[q]["by"]
    return [([doc["_id"][c] for c in by] if by else [], doc["n"], doc["num"]) for doc in cursor]


def mongo_plain(db, collection, q):
    """Raw or masked: group the rows."""
    pipeline = [{"$group": {"_id": mongo_key(q), "n": {"$sum": 1}, "num": {"$sum": mongo_value(q)}}}]
    return to_answers(mongo_rows(db[collection].aggregate(pipeline), q), q)


def mongo_kanon(db, collection, q):
    """k-anonymous: weight 1 / (product of set sizes), unwind the grouped QI arrays, then group."""
    qi_by = [c for c in QUERIES[q]["by"] if c in QIS]
    weight = {"$divide": [1, {"$multiply": [{"$size": f"${c}"} for c in qi_by]}]} if qi_by else 1
    pipeline = [{"$addFields": {"_w": weight}}]
    pipeline += [{"$unwind": f"${c}"} for c in qi_by]
    pipeline.append({"$group": {"_id": mongo_key(q), "n": {"$sum": "$_w"},
                                "num": {"$sum": {"$multiply": ["$_w", mongo_value(q)]}}}})
    return to_answers(mongo_rows(db[collection].aggregate(pipeline), q), q)


def mongo_dp(db, size, q, epsilon=1.0, seed=0):
    """Researcher: read the stored noisy answers."""
    cursor = db["dp_answers"].find({"size": size, "query": q, "epsilon": epsilon, "seed": seed},
                                   {"_id": 0, "group": 1, "answer": 1})
    return {doc["group"]: doc["answer"] for doc in cursor}


# ------------------------------------------------------------------ MySQL
def sql_diag_group(table):
    code = f"FLOOR(CAST({table}.diag_1 AS DECIMAL(10, 2)))"          # "250.83" -> 250
    whens = []
    for name, ranges in DIAG_RULES:
        tests = " OR ".join(f"{code} BETWEEN {low} AND {high}" for low, high in ranges)
        whens.append(f"WHEN {tests} THEN '{name}'")
    return (f"(CASE WHEN {table}.diag_1 IS NULL OR LEFT({table}.diag_1, 1) IN ('V', 'E') THEN 'Other' "
            f"{' '.join(whens)} ELSE 'Other' END)")


def sql_value(q, table):
    spec = QUERIES[q]
    if spec["type"] == "rate":
        if spec["outcome"] == "readmit30":
            return f"({table}.readmitted = '<30')"
        return f"({table}.insulin <> 'No')"
    if spec["type"] == "mean":
        low, high = spec["bounds"]
        return f"LEAST(GREATEST({table}.{spec['column']}, {low}), {high})"
    return "0"


def sql_rows(conn, statement, q):
    cur = conn.cursor()
    cur.execute(statement)
    rows = cur.fetchall()
    cur.close()
    k = len(QUERIES[q]["by"])
    return [(list(r[:k]), r[k], r[k + 1]) for r in rows]


def sql_plain(conn, table, q):
    """Raw or masked: GROUP BY."""
    keys = [sql_diag_group("t") if c == "diag_group" else f"t.`{c}`" for c in QUERIES[q]["by"]]
    select = ", ".join(keys + ["COUNT(*)", f"SUM({sql_value(q, 't')})"])
    statement = f"SELECT {select} FROM {table} AS t"
    if keys:
        statement += " GROUP BY " + ", ".join(str(i + 1) for i in range(len(keys)))
    return to_answers(sql_rows(conn, statement, q), q)


def sql_kanon(conn, table, q):
    """k-anonymous: JSON_TABLE unnests each grouped QI array; weight 1 / (product of set sizes)."""
    keys, joins, sizes = [], [], []
    for c in QUERIES[q]["by"]:
        if c in QIS:
            sql_type = "INT" if c in INT_QIS else "VARCHAR(20)"
            joins.append(f"JSON_TABLE(t.`{c}`, '$[*]' COLUMNS (v {sql_type} PATH '$')) AS j_{c}")
            keys.append(f"j_{c}.v")
            sizes.append(f"JSON_LENGTH(t.`{c}`)")
        else:
            keys.append(sql_diag_group("t") if c == "diag_group" else f"t.`{c}`")
    weight = f"1e0 / ({' * '.join(sizes)})" if sizes else "1e0"     # 1e0 keeps the division in DOUBLE
    select = ", ".join(keys + [f"SUM({weight})", f"SUM({weight} * {sql_value(q, 't')})"])
    statement = f"SELECT {select} FROM {', '.join([f'{table} AS t'] + joins)}"
    if keys:
        statement += " GROUP BY " + ", ".join(str(i + 1) for i in range(len(keys)))
    return to_answers(sql_rows(conn, statement, q), q)


def sql_dp(conn, size, q, epsilon=1.0, seed=0):
    cur = conn.cursor()
    cur.execute("SELECT `group`, answer FROM dp_answers WHERE `size` = %s AND `query` = %s "
                "AND epsilon = %s AND seed = %s", (size, q, epsilon, seed))
    rows = cur.fetchall()
    cur.close()
    return {g: a for g, a in rows}
