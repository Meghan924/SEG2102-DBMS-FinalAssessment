"""Create the MongoDB admin user, once, before authentication is switched on (Phase 3, Member B).

The admin gets the built-in role dbOwner on hospital_privacy only: it can load data, build views and
collections, and create roles and users in that database (docs/access_matrix.md, role "admin").
The login is read from .env (MONGO_ADMIN_USER, MONGO_ADMIN_PASSWORD); the password is never printed.

Run from the repo root while auth is still OFF:
    .venv\\Scripts\\python.exe mongodb\\create_admin.py
"""

from pymongo.errors import OperationFailure

from connect import DB_NAME, env, no_login_db


def main():
    user = env("MONGO_ADMIN_USER")
    admin = no_login_db().client["admin"]          # admin users live in MongoDB's "admin" database
    try:
        admin.command("createUser", user, pwd=env("MONGO_ADMIN_PASSWORD"),
                      roles=[{"role": "dbOwner", "db": DB_NAME}])
    except OperationFailure as err:
        if err.code == 51003:                       # user already exists
            print(f"User {user} already exists, nothing changed")
            return
        raise
    # Read the user back from the database to show what was created
    info = admin.command("usersInfo", user)["users"][0]
    print(f"Created user {info['user']} in database {info['db']} with roles {info['roles']}")


if __name__ == "__main__":
    main()
