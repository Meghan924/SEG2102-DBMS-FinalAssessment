"""Build time and query latency of every approach at every data size, in MongoDB and MySQL (Phase 4, Member C).

Query latency: Q1-Q12 run inside the database, logged in as the user who would run them in the tiered design
    raw            clinician            plain GROUP BY / $group                 (also the no-privacy baseline)
    masked         admin (no role has it in the tiered design)   same query through the masked view
    kanon k2..k50  analyst              sets spread evenly (experiments/db_queries.py)
    dp             researcher           read the stored answers (epsilon 1, seed 0; reading costs the same for any)
  Each query: 1 warm-up run (not timed), then 5 timed runs; median, min and max in milliseconds.
  The tiered design's latency is read from these rows per role (clinician raw, analyst kanon, researcher dp).
  Every answer is compared with the Python results (true_answers.csv, utility_group_errors.csv,
  dp_answers_{size}.csv): column matches_python. A group with no rows counts as answer 0.

Build time:
  python   Mondrian and DP compute times, read from results/kanon_summary.csv and results/dp_summary.csv
  database loading into temporary bench_ collections and tables with the same validators and CHECK constraints
           (raw and k10 per size, dp answers per size), and creating the masked view; 3 repeats, median.
           Load time depends on the number of rows, not on k, so k10 stands for every k.
  The real collections and tables are never touched; every bench_ object is dropped at the end.

No extra indexes in either database (decision 18 Dec). Run from the repo root, takes about 20 minutes:
    .venv\\Scripts\\python.exe experiments\\benchmark.py

Writes results/query_latency.csv, results/build_times.csv and results/benchmark_setup.csv. No patient data.
"""

import ctypes
import datetime
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "mongodb"))
sys.path.append(str(ROOT / "mysql"))
import connect as mg                       # noqa: E402  MongoDB logins (mongodb/connect.py)
import db_queries as D                     # noqa: E402  Q1-Q12 in both databases (experiments/db_queries.py)
import load_data as mongo_load             # noqa: E402  MongoDB loader and validators (mongodb/load_data.py)
import load_dp_answers as mongo_dp         # noqa: E402  dp_answers validator (mongodb/load_dp_answers.py)
import mysql_connect as my                 # noqa: E402  MySQL logins (mysql/mysql_connect.py)
import mysql_load_data as sql_load         # noqa: E402  MySQL loader and CHECK constraints (mysql/mysql_load_data.py)
from queries import QUERIES                # noqa: E402  (privacy/queries.py, put on the path by db_queries)

RESULTS = ROOT / "results"
DATA = ROOT / "data"
SIZES = {"10k": "sample_10k.csv", "40k": "sample_40k.csv", "full": "clean_full.csv"}
K_VALUES = [2, 5, 10, 25, 50]
WARMUP, RUNS = 1, 5              # query latency
BUILD_REPEATS = 3                # load and view timings
LOAD_K = 10                      # k-anonymous release used for the load timing


# ------------------------------------------------------------------ helpers
def bench(name):
    """Every object this script creates or drops starts with bench_, so real data can never be replaced."""
    if not name.startswith("bench_"):
        raise ValueError(f"refusing to touch {name}: only bench_ objects may be created or dropped")
    return name


def time_ms(func):
    """Warm-up, then RUNS timed calls; returns (answers of the warm-up run, list of times in ms)."""
    answers = func()
    for _ in range(WARMUP - 1):
        func()
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        func()
        times.append((time.perf_counter() - start) * 1000)
    return answers, times


def summary(values):
    return {"median": round(statistics.median(values), 4), "min": round(min(values), 4), "max": round(max(values), 4)}


def close(a, b):
    return abs(a - b) <= 1e-6 * max(1.0, abs(b))


def matches(got, expected):
    """Every expected group has the same answer (a missing group counts as 0), and no unknown groups."""
    if set(got) - set(expected):
        return False
    return all(close(got.get(g, 0.0), v) for g, v in expected.items() if pd.notna(v))


# ------------------------------------------------------------------ expected answers from the Python results
def read(name):
    return pd.read_csv(RESULTS / name, dtype={"group": str}, keep_default_na=False, na_values=[""])


def expected_answers():
    """{(size, approach, k, query): {group: answer}} from the committed results files."""
    out = {}
    truth = read("true_answers.csv")
    for (size, q), part in truth.groupby(["size", "query"]):
        out[(size, "raw", None, q)] = out[(size, "masked", None, q)] = dict(zip(part["group"], part["true"]))
    util = read("utility_group_errors.csv")
    kanon = util[util["approach"] == "kanon"]
    for (size, k, q), part in kanon.groupby(["size", "k", "query"]):
        out[(size, "kanon", int(k), q)] = dict(zip(part["group"], part["answer"]))
    for size in SIZES:
        dp = read(f"dp_answers_{size}.csv")
        dp = dp[(dp["epsilon"] == 1.0) & (dp["seed"] == 0)]
        for q, part in dp.groupby("query"):
            out[(size, "dp", None, q)] = dict(zip(part["group"], part["answer"]))
    return out


# ------------------------------------------------------------------ query latency
def latency(dbms, logins, expected):
    """One row per (size, approach, k, query)."""
    rows = []
    for size in SIZES:
        if dbms == "mongodb":
            jobs = [("raw", None, "clinician", lambda q: D.mongo_plain(logins["clinician"], f"patients_raw_{size}", q)),
                    ("masked", None, "admin", lambda q: D.mongo_plain(logins["admin"], f"patients_masked_{size}", q))]
            jobs += [("kanon", k, "analyst", lambda q, k=k: D.mongo_kanon(logins["analyst"], f"patients_k{k}_{size}", q))
                     for k in K_VALUES]
            jobs.append(("dp", None, "researcher", lambda q: D.mongo_dp(logins["researcher"], size, q)))
        else:
            jobs = [("raw", None, "clinician", lambda q: D.sql_plain(logins["clinician"], f"patients_raw_{size}", q)),
                    ("masked", None, "admin", lambda q: D.sql_plain(logins["admin"], f"patients_masked_{size}", q))]
            jobs += [("kanon", k, "analyst", lambda q, k=k: D.sql_kanon(logins["analyst"], f"patients_k{k}_{size}", q))
                     for k in K_VALUES]
            jobs.append(("dp", None, "researcher", lambda q: D.sql_dp(logins["researcher"], size, q)))

        for approach, k, user, run in jobs:
            for q in QUERIES:
                answers, times = time_ms(lambda: run(q))
                ok = matches(answers, expected[(size, approach, k, q)])
                rows.append({"dbms": dbms, "size": size, "approach": approach, "k": k, "user": user, "query": q,
                             **{f"{key}_ms": v for key, v in summary(times).items()},
                             "runs": RUNS, "groups": len(answers), "matches_python": ok})
            part = [r for r in rows if r["size"] == size and r["approach"] == approach and r["k"] == k]
            print(f"  {dbms:<7} {size:<4} {approach:<6} {'' if k is None else f'k{k}':<3} "
                  f"median of 12 queries {statistics.median(r['median_ms'] for r in part):8.2f} ms  "
                  f"answers match Python: {sum(r['matches_python'] for r in part)}/12")
    return rows


# ------------------------------------------------------------------ build time
def python_build_rows():
    """Mondrian and DP compute times measured when the releases were built (one row per size and k / epsilon)."""
    rows = []
    kanon = pd.read_csv(RESULTS / "kanon_summary.csv")
    for r in kanon.itertuples():
        rows.append({"dbms": "python", "size": r.size, "approach": "kanon", "k": r.k, "step": "mondrian",
                     "median_s": r.build_seconds, "min_s": r.build_seconds, "max_s": r.build_seconds,
                     "repeats": 1, "rows": r.rows})
    dp = pd.read_csv(RESULTS / "dp_summary.csv")
    for size, part in dp.groupby("size", sort=False):
        s = summary(part["build_seconds"].tolist())
        rows.append({"dbms": "python", "size": size, "approach": "dp", "k": None, "step": "noisy answers",
                     "median_s": s["median"], "min_s": s["min"], "max_s": s["max"],
                     "repeats": len(part), "rows": None})
    return rows


def repeat(func):
    """Run func BUILD_REPEATS times; func returns seconds; returns the summary."""
    return summary([func() for _ in range(BUILD_REPEATS)])


def build_row(dbms, size, approach, k, step, s, rows):
    return {"dbms": dbms, "size": size, "approach": approach, "k": k, "step": step, "median_s": s["median"],
            "min_s": s["min"], "max_s": s["max"], "repeats": BUILD_REPEATS, "rows": rows}


def mongo_build(db, size, raw, kanon, dp_docs):
    out = []
    s = repeat(lambda: mongo_load.load(db, bench("bench_raw"), raw, mongo_load.raw_schema())[1])
    out.append(build_row("mongodb", size, "raw", None, "load", s, len(raw)))

    def view():
        db.drop_collection(bench("bench_masked"))
        start = time.perf_counter()
        db.command("create", bench("bench_masked"), viewOn="bench_raw",
                   pipeline=[{"$project": {"encounter_id": 0, "patient_nbr": 0}}])
        return time.perf_counter() - start
    out.append(build_row("mongodb", size, "masked", None, "create view", repeat(view), None))

    s = repeat(lambda: mongo_load.load(db, bench("bench_kanon"), kanon, mongo_load.kanon_schema())[1])
    out.append(build_row("mongodb", size, "kanon", LOAD_K, "load", s, len(kanon)))

    def dp_load():
        db.drop_collection(bench("bench_dp"))
        db.create_collection(bench("bench_dp"), validator=mongo_dp.SCHEMA, validationLevel="strict",
                             validationAction="error")
        start = time.perf_counter()
        db[bench("bench_dp")].insert_many([dict(d) for d in dp_docs])     # copies: insert_many adds _id
        return time.perf_counter() - start
    out.append(build_row("mongodb", size, "dp", None, "load", repeat(dp_load), len(dp_docs)))
    return out


def mysql_build(conn, size, raw, kanon, dp):
    out = []
    columns, create = sql_load.raw_table_sql(bench("bench_raw"))
    raw_rows = sql_load.to_rows(raw, columns)
    s = repeat(lambda: sql_load.load(conn, bench("bench_raw"), columns, create, raw_rows)[1])
    out.append(build_row("mysql", size, "raw", None, "load", s, len(raw)))

    keep = [c for c in columns if c not in ("encounter_id", "patient_nbr")]

    def view():
        cur = conn.cursor()
        cur.execute(f"DROP VIEW IF EXISTS {bench('bench_masked')}")
        start = time.perf_counter()
        cur.execute(f"CREATE SQL SECURITY DEFINER VIEW {bench('bench_masked')} AS "
                    f"SELECT {', '.join(f'`{c}`' for c in keep)} FROM bench_raw")
        seconds = time.perf_counter() - start
        cur.close()
        return seconds
    out.append(build_row("mysql", size, "masked", None, "create view", repeat(view), None))

    columns, create = sql_load.kanon_table_sql(bench("bench_kanon"))
    kanon_rows = sql_load.to_rows(kanon, columns, json_cols=sql_load.QIS)
    s = repeat(lambda: sql_load.load(conn, bench("bench_kanon"), columns, create, kanon_rows)[1])
    out.append(build_row("mysql", size, "kanon", LOAD_K, "load", s, len(kanon)))

    columns, create = sql_load.dp_table_sql()
    create = create.replace("CREATE TABLE dp_answers", f"CREATE TABLE {bench('bench_dp')}", 1)
    if bench("bench_dp") not in create:
        raise RuntimeError("could not rename the dp_answers table for the load timing")
    dp_rows = sql_load.to_rows(dp, columns)
    s = repeat(lambda: sql_load.load(conn, bench("bench_dp"), columns, create, dp_rows)[1])
    out.append(build_row("mysql", size, "dp", None, "load", s, len(dp)))
    return out


def build_times():
    rows = python_build_rows()
    db, conn = mg.admin_db(), my.admin_conn()
    try:
        for size, file in SIZES.items():
            raw = mongo_load.read_csv(DATA / file)
            kanon = mongo_load.split_sets(mongo_load.read_csv(DATA / "kanon" / f"patients_k{LOAD_K}_{size}.csv"))
            dp = pd.read_csv(RESULTS / f"dp_answers_{size}.csv", dtype={"group": str},
                             keep_default_na=False).assign(size=size)
            dp_docs = [{"size": size, "query": r.query, "group": r.group, "epsilon": float(r.epsilon),
                        "seed": int(r.seed), "answer": float(r.answer)} for r in dp.itertuples()]
            rows += mongo_build(db, size, raw, kanon, dp_docs)
            rows += mysql_build(conn, size, raw, kanon, dp)
            print(f"  build times done for {size}")
    finally:
        cleanup(db, conn)
        conn.close()
    return rows


def cleanup(db, conn):
    """Drop every bench_ object in both databases."""
    for name in ("bench_masked", "bench_raw", "bench_kanon", "bench_dp"):     # view first
        db.drop_collection(bench(name))
    cur = conn.cursor()
    cur.execute(f"DROP VIEW IF EXISTS {bench('bench_masked')}")
    for name in ("bench_raw", "bench_kanon", "bench_dp"):
        cur.execute(f"DROP TABLE IF EXISTS {bench(name)}")
    cur.close()


# ------------------------------------------------------------------ setup facts for the report
def memory_gb():
    """Installed memory on Windows (GlobalMemoryStatusEx)."""
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                    ("avail", ctypes.c_ulonglong), ("page_total", ctypes.c_ulonglong),
                    ("page_avail", ctypes.c_ulonglong), ("virtual_total", ctypes.c_ulonglong),
                    ("virtual_avail", ctypes.c_ulonglong), ("extended", ctypes.c_ulonglong)]
    status = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return round(status.total / 1024 ** 3, 1)


def processor_name():
    """Processor name as Windows shows it (registry, read only); platform.processor() gives only a family code."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
        return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()


def setup_rows(mongo_admin, sql_admin):
    import mysql.connector
    import pymongo
    cur = sql_admin.cursor()
    cur.execute("SELECT VERSION()")
    mysql_version = cur.fetchone()[0]
    cur.close()
    facts = {
        "run date": datetime.date.today().isoformat(),
        "operating system": platform.platform(),
        "processor": processor_name(),
        "logical cores": os.cpu_count(),
        "memory (GB)": memory_gb(),
        "python": platform.python_version(),
        "pandas": pd.__version__,
        "pymongo": pymongo.version,
        "mysql-connector-python": mysql.connector.__version__,
        "MongoDB server": mongo_admin.command("buildInfo")["version"],
        "MySQL server": mysql_version,
        "extra indexes": "none (MongoDB _id and MySQL primary key only)",
        "latency": f"{WARMUP} warm-up run, then {RUNS} timed runs; median",
        "build": f"{BUILD_REPEATS} repeats into bench_ copies; median",
    }
    return [{"item": k, "value": v} for k, v in facts.items()]


def main():
    expected = expected_answers()
    mongo_logins = {"admin": mg.admin_db(), **{u: mg.user_db(u) for u in mg.ROLE_USERS}}
    sql_logins = {"admin": my.admin_conn(), **{u: my.user_conn(u) for u in my.ROLE_USERS}}
    pd.DataFrame(setup_rows(mongo_logins["admin"], sql_logins["admin"])).to_csv(
        RESULTS / "benchmark_setup.csv", index=False)

    print("Query latency")
    lat = pd.DataFrame(latency("mongodb", mongo_logins, expected) + latency("mysql", sql_logins, expected))
    for conn in sql_logins.values():
        conn.close()
    lat.astype({"k": "Int64"}).to_csv(RESULTS / "query_latency.csv", index=False)

    print("Build time")
    build = pd.DataFrame(build_times()).astype({"k": "Int64", "rows": "Int64"})
    build.to_csv(RESULTS / "build_times.csv", index=False)

    print(f"Answers matching the Python results: {lat['matches_python'].sum()} of {len(lat)}")
    print("Saved results/query_latency.csv, results/build_times.csv, results/benchmark_setup.csv")


if __name__ == "__main__":
    main()
