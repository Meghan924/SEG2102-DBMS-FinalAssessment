"""Create the MySQL admin user, once, logged in as root (Phase 3, Member B, MySQL baseline).

The admin gets every privilege on hospital_privacy only, plus the server-wide privileges MySQL needs
for managing users and roles (CREATE USER, CREATE ROLE, DROP ROLE, ROLE_ADMIN). MySQL cannot limit
user and role management to one database, unlike MongoDB's dbOwner role: this is compared in the report.
The login is read from .env (MYSQL_ADMIN_USER, MYSQL_ADMIN_PASSWORD); the password is never printed.

Run from the repo root:
    .venv\\Scripts\\python.exe mysql\\mysql_create_admin.py
"""

from mysql_connect import ACCOUNT_HOST, DB_NAME, env, root_conn


def main():
    user = env("MYSQL_ADMIN_USER")
    account = f"'{user}'@'{ACCOUNT_HOST}'"
    conn = root_conn()
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
    cur.execute("SELECT COUNT(*) FROM mysql.user WHERE user = %s AND host = %s", (user, ACCOUNT_HOST))
    if cur.fetchone()[0]:
        print(f"User {user} already exists, nothing changed")
        return
    cur.execute(f"CREATE USER {account} IDENTIFIED BY %s", (env("MYSQL_ADMIN_PASSWORD"),))
    cur.execute(f"GRANT ALL PRIVILEGES ON {DB_NAME}.* TO {account} WITH GRANT OPTION")
    cur.execute(f"GRANT CREATE USER, CREATE ROLE, DROP ROLE ON *.* TO {account}")
    cur.execute(f"GRANT ROLE_ADMIN ON *.* TO {account}")
    # Read the grants back from MySQL to show what was created
    cur.execute(f"SHOW GRANTS FOR {account}")
    print(f"Created user {user}@{ACCOUNT_HOST} with:")
    for (grant,) in cur.fetchall():
        print("  ", grant)
    conn.close()


if __name__ == "__main__":
    main()
