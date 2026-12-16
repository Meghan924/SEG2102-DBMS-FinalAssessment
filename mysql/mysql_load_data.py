"""Load the same data into MySQL as into MongoDB, with the same validation rules (Phase 3, Member B, MySQL baseline).

Creates in hospital_privacy (same names as the MongoDB collections):
    patients_raw_{size}      cleaned data, all 49 columns                    (3 tables)
    patients_k{k}_{size}     Mondrian releases, QI values as JSON arrays     (15 tables)
    dp_answers               noisy DP answers from results/dp_answers_{size}.csv
Each table has row_id as an auto-numbered primary key (like MongoDB's _id) and no other index.

The CHECK constraints are generated from the MongoDB validator rules in mongodb/load_data.py, so both
DBMSs enforce exactly the same allowed values and ranges:
    value list  -> CHECK (col IN (...))           whole-number range -> CHECK (col BETWEEN a AND b)
    pattern     -> CHECK (REGEXP_LIKE(col, ...))  null allowed only where MongoDB allows it
    QI arrays   -> CHECK (JSON_SCHEMA_VALID(...)) with the same item rules
A row that breaks a rule is refused with MySQL error 3819.

Tables are dropped and rebuilt on every run. Runs as the admin user (mysql/mysql_connect.py).

Run from the repo root (after privacy/dp_service.py and mysql/mysql_create_admin.py):
    .venv\\Scripts\\python.exe mysql\\mysql_load_data.py
"""

import importlib.util
import json
import sys
import time
from pathlib import Path

import mysql.connector
import pandas as pd

from mysql_connect import DB_NAME, admin_conn

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"

# Use the MongoDB rules as the single source of truth (mongodb/load_data.py).
# mongodb/ is put on the search path only while that file loads, so no other import can pick up a MongoDB script.
sys.path.append(str(ROOT / "mongodb"))
_spec = importlib.util.spec_from_file_location("mongo_rules", ROOT / "mongodb" / "load_data.py")
mongo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mongo)
sys.path.remove(str(ROOT / "mongodb"))

SIZES = mongo.SIZES                 # {"10k": "sample_10k.csv", ...}
K_VALUES = mongo.K_VALUES
QIS = mongo.QIS
BATCH = 2000                        # rows per INSERT


def quote(value):
    """SQL text literal for a fixed rule value (only our own constants, never user input)."""
    return "'" + str(value).replace("'", "''") + "'"


def column_sql(col, rule):
    """One column definition plus its CHECK constraint, translated from a MongoDB rule."""
    name = f"`{col}`"
    types = rule.get("bsonType", "string")
    nullable = isinstance(types, list) and "null" in types
    if types == "int":
        sql_type = "INT"
    elif col == "medical_specialty":
        sql_type = "VARCHAR(64)"
    else:
        sql_type = "VARCHAR(20)"
    checks = []
    if "enum" in rule:
        checks.append(f"{name} IN ({', '.join(quote(v) for v in rule['enum'])})")
    if "minimum" in rule:
        checks.append(f"{name} >= {rule['minimum']}")
    if "maximum" in rule:
        checks.append(f"{name} <= {rule['maximum']}")
    if "pattern" in rule:
        checks.append(f"REGEXP_LIKE({name}, {quote(rule['pattern'])}, 'c')")
    sql = f"{name} {sql_type} {'NULL' if nullable else 'NOT NULL'}"
    if checks:
        sql += f" CHECK ({' AND '.join(checks)})"
    return sql


def json_schema(rule):
    """MongoDB item rule -> JSON Schema for one QI array (used by JSON_SCHEMA_VALID)."""
    item = {"enum": rule["enum"]} if "enum" in rule else {
        "type": "integer", "minimum": rule["minimum"], "maximum": rule["maximum"]}
    return {"type": "array", "minItems": 1, "uniqueItems": True, "items": item}


def qi_array_sql(col):
    schema = quote(json.dumps(json_schema(mongo.QI_RULES[col])))
    return f"`{col}` JSON NOT NULL CHECK (JSON_SCHEMA_VALID({schema}, `{col}`))"


def raw_table_sql(name):
    rules = {"encounter_id": mongo.int_range(1), "patient_nbr": mongo.int_range(1),
             **mongo.QI_RULES, **mongo.OTHER_RULES}
    cols = [column_sql(c, r) for c, r in rules.items()]
    return list(rules), f"CREATE TABLE {name} (row_id INT AUTO_INCREMENT PRIMARY KEY, {', '.join(cols)})"


def kanon_table_sql(name):
    cols = ["`class_id` INT NOT NULL CHECK (`class_id` >= 0)"]
    cols += [qi_array_sql(c) for c in QIS]
    cols += [column_sql(c, r) for c, r in mongo.OTHER_RULES.items()]
    names = ["class_id", *QIS, *mongo.OTHER_RULES]
    return names, f"CREATE TABLE {name} (row_id INT AUTO_INCREMENT PRIMARY KEY, {', '.join(cols)})"


def dp_table_sql():
    queries = ", ".join(quote(f"Q{i}") for i in range(1, 13))
    sizes = ", ".join(quote(s) for s in SIZES)
    return (["size", "query", "group", "epsilon", "seed", "answer"],
            "CREATE TABLE dp_answers (row_id INT AUTO_INCREMENT PRIMARY KEY, "
            f"`size` VARCHAR(4) NOT NULL CHECK (`size` IN ({sizes})), "
            f"`query` VARCHAR(3) NOT NULL CHECK (`query` IN ({queries})), "
            "`group` VARCHAR(64) NOT NULL, "
            "`epsilon` DOUBLE NOT NULL CHECK (`epsilon` > 0), "
            "`seed` INT NOT NULL CHECK (`seed` >= 0), "
            "`answer` DOUBLE NOT NULL)")


def load(conn, name, columns, create_sql, rows):
    """Drop the table, create it, insert the rows in batches, return (rows stored, seconds)."""
    cur = conn.cursor()
    cur.execute(f"DROP TABLE IF EXISTS {name}")
    cur.execute(create_sql)
    insert = (f"INSERT INTO {name} ({', '.join(f'`{c}`' for c in columns)}) "
              f"VALUES ({', '.join(['%s'] * len(columns))})")
    start = time.perf_counter()
    for i in range(0, len(rows), BATCH):
        cur.executemany(insert, rows[i:i + BATCH])
    conn.commit()
    seconds = time.perf_counter() - start
    cur.execute(f"SELECT COUNT(*) FROM {name}")
    stored = cur.fetchone()[0]
    if stored != len(rows):
        raise RuntimeError(f"{name}: {stored} rows stored, {len(rows)} expected")
    return stored, seconds


def to_rows(df, columns, json_cols=()):
    """DataFrame -> list of tuples; missing values become None (NULL); QI lists become JSON text."""
    out = df[columns].astype(object).where(df[columns].notna(), None)
    for col in json_cols:
        out[col] = out[col].map(json.dumps)
    return list(out.itertuples(index=False, name=None))


def check_validation(conn):
    """Quick check that the CHECK constraints work: a row with age 'abc' must be refused (error 3819)."""
    cur = conn.cursor()
    cur.execute("SELECT * FROM patients_raw_10k LIMIT 1")
    names = [d[0] for d in cur.description][1:]           # without row_id
    row = list(cur.fetchone()[1:])
    row[names.index("age")] = "abc"
    try:
        cur.execute(f"INSERT INTO patients_raw_10k ({', '.join(f'`{c}`' for c in names)}) "
                    f"VALUES ({', '.join(['%s'] * len(names))})", row)
    except mysql.connector.Error as err:
        conn.rollback()
        return f"refused, error {err.errno}"
    conn.rollback()
    raise RuntimeError("validation check failed: a row with age 'abc' was accepted")


def main():
    conn = admin_conn()
    for size, file in SIZES.items():
        raw = mongo.read_csv(DATA / file)
        name = f"patients_raw_{size}"
        columns, create = raw_table_sql(name)
        rows, secs = load(conn, name, columns, create, to_rows(raw, columns))
        print(f"{name:<18} {rows:>6} rows  {secs:5.2f}s")

        for k in K_VALUES:
            kanon = mongo.split_sets(mongo.read_csv(DATA / "kanon" / f"patients_k{k}_{size}.csv"))
            name = f"patients_k{k}_{size}"
            columns, create = kanon_table_sql(name)
            rows, secs = load(conn, name, columns, create, to_rows(kanon, columns, json_cols=QIS))
            print(f"{name:<18} {rows:>6} rows  {secs:5.2f}s")

    dp = pd.concat([pd.read_csv(RESULTS / f"dp_answers_{size}.csv", dtype={"group": str},
                                keep_default_na=False).assign(size=size) for size in SIZES])
    columns, create = dp_table_sql()
    rows, secs = load(conn, "dp_answers", columns, create, to_rows(dp, columns))
    print(f"{'dp_answers':<18} {rows:>6} rows  {secs:5.2f}s")

    print("Validation check, age 'abc' in patients_raw_10k:", check_validation(conn))
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = %s "
                "AND table_type = 'BASE TABLE'", (DB_NAME,))
    print(f"Done: {cur.fetchone()[0]} tables now in {DB_NAME}")
    conn.close()


if __name__ == "__main__":
    main()
