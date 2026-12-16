"""Masked views, custom roles and read-only users in MongoDB (Phase 3, Member B).

Builds what docs/access_matrix.md describes, logged in as the admin user:
    views  patients_masked_{size}   raw data without encounter_id and patient_nbr ("masking only" approach;
                                    no role is given it, the experiments read it as admin)
    roles  clinician_role           find on patients_raw_{size}
           analyst_role             find on patients_k{k}_{size}
           researcher_role          find on dp_answers (filled by the admin with the DP answers)
    users  clinician, analyst, researcher, each with only its own role; passwords from .env
"find" is the only action given, so these users can read (find and aggregate) but never write.
Views, roles and users are dropped and rebuilt on every run.

Run from the repo root, after mongodb/load_data.py, mongodb/create_admin.py and switching auth on:
    .venv\\Scripts\\python.exe mongodb\\setup_roles.py
"""

from pymongo.errors import OperationFailure

from connect import DB_NAME, ROLE_USERS, admin_db, env, no_login_db

SIZES = ["10k", "40k", "full"]
K_VALUES = [2, 5, 10, 25, 50]

# The collections each role may read (least privilege: only its own tier)
ROLE_COLLECTIONS = {
    "clinician": [f"patients_raw_{size}" for size in SIZES],
    "analyst": [f"patients_k{k}_{size}" for size in SIZES for k in K_VALUES],
    "researcher": ["dp_answers"],
}

# The masked view removes the two direct identifiers and keeps every other field
MASK_PIPELINE = [{"$project": {"encounter_id": 0, "patient_nbr": 0}}]


def make_views(db):
    for size in SIZES:
        name = f"patients_masked_{size}"
        db.drop_collection(name)                      # also drops a view
        db.command("create", name, viewOn=f"patients_raw_{size}", pipeline=MASK_PIPELINE)


def make_roles_and_users(db):
    for user in ROLE_USERS:
        role = f"{user}_role"
        # Remove the old user and role first so the script can be run again
        if db.command("usersInfo", user)["users"]:
            db.command("dropUser", user)
        if db.command("rolesInfo", role)["roles"]:
            db.command("dropRole", role)
        privileges = [{"resource": {"db": DB_NAME, "collection": name}, "actions": ["find"]}
                      for name in ROLE_COLLECTIONS[user]]
        db.command("createRole", role, privileges=privileges, roles=[])
        db.command("createUser", user, pwd=env(f"MONGO_{user.upper()}_PASSWORD"), roles=[role])


def check_auth_is_on():
    """Reading without a login must be refused (code 13, Unauthorized); otherwise auth is still off."""
    try:
        no_login_db()["patients_raw_10k"].find_one()
    except OperationFailure as err:
        return f"refused, code {err.code}"
    raise SystemExit("Auth is OFF: a read without login worked. Switch on authorization first.")


def report(db):
    """Print what is now in the database, read back from MongoDB itself."""
    for size in SIZES:
        name = f"patients_masked_{size}"
        doc = db[name].find_one()
        hidden = [f for f in ("encounter_id", "patient_nbr") if f not in doc]
        print(f"view {name:<20} {db[name].count_documents({}):>6} documents, hides {hidden}")
    for user in ROLE_USERS:
        role_info = db.command("rolesInfo", f"{user}_role", showPrivileges=True)["roles"][0]
        targets = [p["resource"]["collection"] for p in role_info["privileges"]]
        actions = sorted({a for p in role_info["privileges"] for a in p["actions"]})
        user_roles = [r["role"] for r in db.command("usersInfo", user)["users"][0]["roles"]]
        print(f"user {user:<11} roles {user_roles}  {actions} on {len(targets)} collection(s): "
              f"{targets[0]}{' ...' if len(targets) > 1 else ''}")


def main():
    print("Auth check, read without login:", check_auth_is_on())
    db = admin_db()
    make_views(db)
    make_roles_and_users(db)
    report(db)


if __name__ == "__main__":
    main()
