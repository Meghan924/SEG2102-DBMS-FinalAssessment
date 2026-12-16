"""Masked views, roles and read-only users in MySQL (Phase 3, Member B, MySQL baseline).

Builds the same access matrix as mongodb/setup_roles.py (docs/access_matrix.md), logged in as the admin user:
    views  patients_masked_{size}   SQL SECURITY DEFINER, all columns except row_id, encounter_id, patient_nbr;
                                    no role is given it, the experiments read it as admin
    roles  clinician_role           SELECT on patients_raw_{size}
           analyst_role             SELECT on patients_k{k}_{size}
           researcher_role          SELECT on dp_answers
    users  clinician, analyst, researcher @localhost, each with only its own role as DEFAULT ROLE
           (this server has activate_all_roles_on_login = 0, so a role must be the default to be active)
SELECT is the only privilege given, so these users can read but never write.
Views, roles and users are dropped and rebuilt on every run.

Run from the repo root, after mysql/mysql_load_data.py:
    .venv\\Scripts\\python.exe mysql\\mysql_setup_roles.py
"""

from mysql_connect import ACCOUNT_HOST, DB_NAME, ROLE_USERS, admin_conn, env, user_conn

SIZES = ["10k", "40k", "full"]
K_VALUES = [2, 5, 10, 25, 50]

# The tables each role may read (least privilege: only its own tier)
ROLE_TABLES = {
    "clinician": [f"patients_raw_{size}" for size in SIZES],
    "analyst": [f"patients_k{k}_{size}" for size in SIZES for k in K_VALUES],
    "researcher": ["dp_answers"],
}
HIDDEN = ["row_id", "encounter_id", "patient_nbr"]   # left out of the masked views


def make_views(cur):
    for size in SIZES:
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
                    "AND table_name = %s ORDER BY ordinal_position", (DB_NAME, f"patients_raw_{size}"))
        keep = [c for (c,) in cur.fetchall() if c not in HIDDEN]
        cur.execute(f"CREATE OR REPLACE SQL SECURITY DEFINER VIEW patients_masked_{size} AS "
                    f"SELECT {', '.join(f'`{c}`' for c in keep)} FROM patients_raw_{size}")


def make_roles_and_users(cur):
    for user in ROLE_USERS:
        role = f"'{user}_role'"
        account = f"'{user}'@'{ACCOUNT_HOST}'"
        # Remove the old user and role first so the script can be run again
        cur.execute(f"DROP USER IF EXISTS {account}")
        cur.execute(f"DROP ROLE IF EXISTS {role}")
        cur.execute(f"CREATE ROLE {role}")
        for table in ROLE_TABLES[user]:
            cur.execute(f"GRANT SELECT ON {DB_NAME}.{table} TO {role}")
        cur.execute(f"CREATE USER {account} IDENTIFIED BY %s", (env(f"MYSQL_{user.upper()}_PASSWORD"),))
        cur.execute(f"GRANT {role} TO {account}")
        cur.execute(f"SET DEFAULT ROLE {role} TO {account}")


def report(cur):
    """Print what is now in the database, read back from MySQL itself."""
    for size in SIZES:
        name = f"patients_masked_{size}"
        cur.execute(f"SELECT COUNT(*) FROM {name}")
        count = cur.fetchone()[0]
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = %s "
                    "AND table_name = %s", (DB_NAME, name))
        cols = {c for (c,) in cur.fetchall()}
        hidden = [c for c in ("encounter_id", "patient_nbr") if c not in cols]
        print(f"view {name:<20} {count:>6} rows, hides {hidden}")
    # Each user logs in and reports its own active role and what that role may do
    for user in ROLE_USERS:
        conn = user_conn(user)
        ucur = conn.cursor()
        ucur.execute("SELECT CURRENT_ROLE()")
        active = ucur.fetchone()[0]
        ucur.execute(f"SHOW GRANTS FOR CURRENT_USER() USING '{user}_role'")
        table_grants = [g for (g,) in ucur.fetchall() if f"ON `{DB_NAME}`." in g]
        tables = [g.split(f"`{DB_NAME}`.`")[1].split("`")[0] for g in table_grants]
        privileges = sorted({g.split(" ON ")[0].replace("GRANT ", "") for g in table_grants})
        print(f"user {user:<11} logs in with role {active}  {privileges} on {len(tables)} table(s): "
              f"{tables[0]}{' ...' if len(tables) > 1 else ''}")
        conn.close()


def main():
    conn = admin_conn()
    cur = conn.cursor()
    make_views(cur)
    make_roles_and_users(cur)
    report(cur)
    conn.close()


if __name__ == "__main__":
    main()
