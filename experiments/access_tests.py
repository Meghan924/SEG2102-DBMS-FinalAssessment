"""Access-control tests T01-T18 in MongoDB and MySQL (Phase 3, Member B).

Each test logs in as one user and tries one action; it passes when the result is what docs/access_matrix.md
says: the action works, or the database refuses it with the expected code.
    MongoDB: 13 Unauthorized, 18 AuthenticationFailed, 121 DocumentValidationFailure
    MySQL:   1142 table access denied, 1143 column access denied, 1045 login refused, 3819 check constraint

Safety: every write that is expected to be refused uses a document or row that would also fail validation, or an
update that matches no row, so nothing changes even if a test fails. T13, T16 and T17 create short-lived test users
(t13_user, masking_reader) and drop them at the end, also if a test crashes.

Run from the repo root (after mongodb/setup_roles.py and mysql/mysql_setup_roles.py):
    .venv\\Scripts\\python.exe experiments\\access_tests.py

Writes results/access_tests.csv (test, dbms, user, action, expected, actual, passed). No patient data.
"""

import secrets
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.append(str(ROOT / "mongodb"))
sys.path.append(str(ROOT / "mysql"))
import connect as mg                      # noqa: E402  MongoDB logins (mongodb/connect.py)
import mysql.connector                    # noqa: E402
import mysql_connect as my                # noqa: E402  MySQL logins (mysql/mysql_connect.py)
from pymongo.errors import OperationFailure  # noqa: E402

RESULTS = ROOT / "results"
RAW, MASKED, KANON, DP = "patients_raw_full", "patients_masked_full", "patients_k10_full", "dp_answers"
IDS = ["encounter_id", "patient_nbr"]
TEST_USERS = ["t13_user", "masking_reader"]
ALL_OBJECTS = ([f"patients_raw_{s}" for s in ("10k", "40k", "full")]
               + [f"patients_masked_{s}" for s in ("10k", "40k", "full")]
               + [f"patients_k{k}_{s}" for s in ("10k", "40k", "full") for k in (2, 5, 10, 25, 50)] + [DP])

results = []


# ------------------------------------------------------------------ helpers
def try_action(dbms, action):
    """Run action(); return "allowed" or "refused <code>"."""
    try:
        action()
        return "allowed"
    except OperationFailure as err:                       # MongoDB
        return f"refused {err.code}"
    except mysql.connector.Error as err:                  # MySQL
        return f"refused {err.errno}"


def record(test, dbms, user, action_text, expected, actual):
    """Store one result.

    expected: "allowed" or "refused <code>" for every step, or a list with one expected result per step.
    actual:   one result, or a list with one result per step.
    """
    actual_list = actual if isinstance(actual, list) else [actual]
    expected_list = expected if isinstance(expected, list) else [expected] * len(actual_list)
    passed = actual_list == expected_list
    expected_text, actual_text = " / ".join(expected_list), " / ".join(actual_list)
    results.append({"test": test, "dbms": dbms, "user": user, "action": action_text,
                    "expected": expected_text, "actual": actual_text, "passed": passed})
    print(f"{test} {dbms:<7} {user:<15} {'PASS' if passed else 'FAIL'}  expected {expected_text:<22} got {actual_text}")


def sql(conn, statement, params=None):
    """Run one SQL statement on a MySQL connection and fetch any rows."""
    cur = conn.cursor()
    cur.execute(statement, params)
    rows = cur.fetchall() if cur.with_rows else None
    cur.close()
    return rows


# ------------------------------------------------------------------ MongoDB
def mongo_tests():
    admin = mg.admin_db()
    clin, ana, res = mg.user_db("clinician"), mg.user_db("analyst"), mg.user_db("researcher")
    bad_doc = {"_access_test": 1}             # fails validation too, so it can never be stored
    M = "mongodb"

    record("T01", M, "clinician", f"find {RAW}", "allowed", try_action(M, lambda: clin[RAW].find_one()))
    record("T02", M, "clinician", f"find {KANON}", "refused 13", try_action(M, lambda: clin[KANON].find_one()))
    record("T03", M, "clinician", f"insert and update {RAW}", "refused 13",
           [try_action(M, lambda: clin[RAW].insert_one(dict(bad_doc))),
            try_action(M, lambda: clin[RAW].update_one({"encounter_id": -1}, {"$set": {"age": "x"}}))])

    def t04():
        leaked = ana[KANON].count_documents({"$or": [{f: {"$exists": True}} for f in IDS]})
        if leaked:
            raise OperationFailure(f"{leaked} documents hold identifiers", code=-1)
        ana[KANON].find_one()
    record("T04", M, "analyst", f"find {KANON}, no identifiers", "allowed", try_action(M, t04))
    record("T05", M, "analyst", f"find {RAW}", "refused 13", try_action(M, lambda: ana[RAW].find_one()))
    record("T06", M, "analyst", f"find {MASKED}", "refused 13", try_action(M, lambda: ana[MASKED].find_one()))
    record("T07", M, "analyst", f"$lookup {KANON} -> {RAW}", "refused 13", try_action(M, lambda: list(
        ana[KANON].aggregate([{"$lookup": {"from": RAW, "pipeline": [], "as": "x"}}, {"$limit": 1}]))))
    record("T08", M, "analyst", f"create view over {RAW}", "refused 13",
           try_action(M, lambda: ana.command("create", "t08_view", viewOn=RAW, pipeline=[])))
    record("T09", M, "analyst", f"update {KANON}", "refused 13",
           try_action(M, lambda: ana[KANON].update_one({"class_id": -1}, {"$set": {"class_id": -2}})))
    record("T10", M, "researcher", f"find {DP}", "allowed", try_action(M, lambda: res[DP].find_one()))
    record("T11", M, "researcher", f"find {RAW}, {MASKED}, {KANON}", "refused 13",
           [try_action(M, lambda n=n: res[n].find_one()) for n in (RAW, MASKED, KANON)])
    record("T12", M, "researcher", f"count {RAW}", "refused 13",
           try_action(M, lambda: res[RAW].count_documents({})))

    def t13():
        for name in ALL_OBJECTS:
            admin[name].find_one()
        admin.command("createUser", "t13_user", pwd=secrets.token_urlsafe(16), roles=[])
        admin.command("dropUser", "t13_user")
    record("T13", M, "admin", "find every object; create and drop a user", "allowed", try_action(M, t13))
    record("T14", M, "no login", f"find {RAW}", "refused 13", try_action(M, lambda: mg.no_login_db()[RAW].find_one()))
    record("T15", M, "clinician", "log in with a wrong password", "refused 18",
           try_action(M, lambda: mg.user_db("clinician", "wrong-password")[RAW].find_one()))

    # T16: a test-only user who may read the masked view and nothing else
    password = secrets.token_urlsafe(16)
    admin.command("createRole", "masking_reader_role", roles=[],
                  privileges=[{"resource": {"db": mg.DB_NAME, "collection": MASKED}, "actions": ["find"]}])
    admin.command("createUser", "masking_reader", pwd=password, roles=["masking_reader_role"])
    reader = mg.user_db("masking_reader", password)
    record("T16", M, "masking_reader", f"find {MASKED}, then {RAW}", ["allowed", "refused 13"],
           [try_action(M, lambda: reader[MASKED].find_one()), try_action(M, lambda: reader[RAW].find_one())])

    def t18():
        bad = admin["patients_raw_10k"].find_one({}, {"_id": 0})
        bad["age"] = "abc"
        admin["patients_raw_10k"].insert_one(bad)
    record("T18", M, "admin", "insert a document with age 'abc'", "refused 121", try_action(M, t18))


def mongo_cleanup():
    admin = mg.admin_db()
    for user in TEST_USERS:
        if admin.command("usersInfo", user)["users"]:
            admin.command("dropUser", user)
    if admin.command("rolesInfo", "masking_reader_role")["roles"]:
        admin.command("dropRole", "masking_reader_role")
    admin.drop_collection("t08_view")       # only exists if T08 failed


# ------------------------------------------------------------------ MySQL
def mysql_tests():
    admin = my.admin_conn()
    clin, ana, res = my.user_conn("clinician"), my.user_conn("analyst"), my.user_conn("researcher")
    S = "mysql"

    record("T01", S, "clinician", f"SELECT {RAW}", "allowed",
           try_action(S, lambda: sql(clin, f"SELECT * FROM {RAW} LIMIT 1")))
    record("T02", S, "clinician", f"SELECT {KANON}", "refused 1142",
           try_action(S, lambda: sql(clin, f"SELECT * FROM {KANON} LIMIT 1")))
    record("T03", S, "clinician", f"INSERT and UPDATE {RAW}", "refused 1142",
           [try_action(S, lambda: sql(clin, f"INSERT INTO {RAW} (age) VALUES ('abc')")),
            try_action(S, lambda: sql(clin, f"UPDATE {RAW} SET age = 'x' WHERE row_id = -1"))])

    def t04():
        cur = ana.cursor()
        cur.execute(f"SELECT * FROM {KANON} LIMIT 1")
        cur.fetchall()
        leaked = [d[0] for d in cur.description if d[0] in IDS]
        cur.close()
        if leaked:
            raise mysql.connector.Error(msg=f"identifier columns {leaked}", errno=-1)
    record("T04", S, "analyst", f"SELECT {KANON}, no identifiers", "allowed", try_action(S, t04))
    record("T05", S, "analyst", f"SELECT {RAW}", "refused 1142",
           try_action(S, lambda: sql(ana, f"SELECT * FROM {RAW} LIMIT 1")))
    record("T06", S, "analyst", f"SELECT {MASKED}", "refused 1142",
           try_action(S, lambda: sql(ana, f"SELECT * FROM {MASKED} LIMIT 1")))
    record("T07", S, "analyst", f"JOIN {KANON} with {RAW}", "refused 1142", try_action(S, lambda: sql(
        ana, f"SELECT * FROM {KANON} k JOIN {RAW} r ON k.row_id = r.row_id LIMIT 1")))
    record("T08", S, "analyst", f"CREATE VIEW over {RAW}", "refused 1142",
           try_action(S, lambda: sql(ana, f"CREATE VIEW t08_view AS SELECT * FROM {RAW}")))
    record("T09", S, "analyst", f"UPDATE {KANON}", "refused 1142",
           try_action(S, lambda: sql(ana, f"UPDATE {KANON} SET class_id = class_id WHERE row_id = -1")))
    record("T10", S, "researcher", f"SELECT {DP}", "allowed",
           try_action(S, lambda: sql(res, f"SELECT * FROM {DP} LIMIT 1")))
    record("T11", S, "researcher", f"SELECT {RAW}, {MASKED}, {KANON}", "refused 1142",
           [try_action(S, lambda n=n: sql(res, f"SELECT * FROM {n} LIMIT 1")) for n in (RAW, MASKED, KANON)])
    record("T12", S, "researcher", f"COUNT(*) {RAW}", "refused 1142",
           try_action(S, lambda: sql(res, f"SELECT COUNT(*) FROM {RAW}")))

    def t13():
        for name in ALL_OBJECTS:
            sql(admin, f"SELECT * FROM {name} LIMIT 1")
        sql(admin, "CREATE USER 't13_user'@'localhost' IDENTIFIED BY %s", (secrets.token_urlsafe(16),))
        sql(admin, "DROP USER 't13_user'@'localhost'")
    record("T13", S, "admin", "SELECT every object; create and drop a user", "allowed", try_action(S, t13))
    record("T14", S, "no login", f"SELECT {RAW}", "refused 1045",
           try_action(S, lambda: my.user_conn("", "")))
    record("T15", S, "clinician", "log in with a wrong password", "refused 1045",
           try_action(S, lambda: my.user_conn("clinician", "wrong-password")))

    # T16: a test-only user with SELECT on the masked view only (DEFINER view hides the raw table)
    password = secrets.token_urlsafe(16)
    sql(admin, "CREATE USER 'masking_reader'@'localhost' IDENTIFIED BY %s", (password,))
    sql(admin, f"GRANT SELECT ON {my.DB_NAME}.{MASKED} TO 'masking_reader'@'localhost'")
    reader = my.user_conn("masking_reader", password)
    record("T16", S, "masking_reader", f"SELECT {MASKED}, then {RAW}", ["allowed", "refused 1142"],
           [try_action(S, lambda: sql(reader, f"SELECT * FROM {MASKED} LIMIT 1")),
            try_action(S, lambda: sql(reader, f"SELECT * FROM {RAW} LIMIT 1"))])
    reader.close()

    # T17: column-level grant on the raw table: every column except the identifiers
    cols = [c for (c,) in sql(admin, "SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
                                     "AND table_name = %s", (my.DB_NAME, RAW)) if c not in IDS]
    sql(admin, f"GRANT SELECT ({', '.join(f'`{c}`' for c in cols)}) ON {my.DB_NAME}.{RAW} "
               "TO 'masking_reader'@'localhost'")
    reader = my.user_conn("masking_reader", password)
    # Three steps (changed 16 Dec with Meghan's OK): SELECT * needs a table privilege, so MySQL answers it with 1142;
    # naming an identifier column shows the column-level block itself (1143)
    record("T17", S, "masking_reader", f"SELECT allowed columns of {RAW}, then encounter_id, then SELECT *",
           ["allowed", "refused 1143", "refused 1142"],
           [try_action(S, lambda: sql(reader, f"SELECT age, race, readmitted FROM {RAW} LIMIT 1")),
            try_action(S, lambda: sql(reader, f"SELECT encounter_id FROM {RAW} LIMIT 1")),
            try_action(S, lambda: sql(reader, f"SELECT * FROM {RAW} LIMIT 1"))])
    reader.close()

    def t18():
        cur = admin.cursor()
        cur.execute("SELECT * FROM patients_raw_10k LIMIT 1")
        names = [d[0] for d in cur.description][1:]            # without row_id
        row = list(cur.fetchone()[1:])
        cur.close()
        row[names.index("age")] = "abc"
        sql(admin, f"INSERT INTO patients_raw_10k ({', '.join(f'`{c}`' for c in names)}) "
                   f"VALUES ({', '.join(['%s'] * len(names))})", row)
    record("T18", S, "admin", "insert a row with age 'abc'", "refused 3819", try_action(S, t18))


def mysql_cleanup():
    admin = my.admin_conn()
    for user in TEST_USERS:
        sql(admin, f"DROP USER IF EXISTS '{user}'@'localhost'")
    sql(admin, "DROP VIEW IF EXISTS t08_view")             # only exists if T08 failed
    admin.close()


def main():
    try:
        mongo_tests()
    finally:
        mongo_cleanup()
    try:
        mysql_tests()
    finally:
        mysql_cleanup()
    table = pd.DataFrame(results)
    table.to_csv(RESULTS / "access_tests.csv", index=False)
    for dbms, part in table.groupby("dbms", sort=False):
        print(f"{dbms}: {part['passed'].sum()} of {len(part)} tests passed")
    print("Saved results/access_tests.csv")


if __name__ == "__main__":
    main()
