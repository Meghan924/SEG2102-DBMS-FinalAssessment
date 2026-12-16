"""Shared MongoDB connections (Phase 3, Member B).

All logins come from .env through python-dotenv; nothing secret is written in code.
.env names used:
    MONGO_URI                  server address only, for example mongodb://localhost:27017 (no user or password in it)
    MONGO_ADMIN_USER           admin login (created by mongodb/create_admin.py, stored in the "admin" database)
    MONGO_ADMIN_PASSWORD
    MONGO_CLINICIAN_PASSWORD   passwords of the three read-only users (created by mongodb/setup_roles.py,
    MONGO_ANALYST_PASSWORD     stored in the hospital_privacy database)
    MONGO_RESEARCHER_PASSWORD
"""

import os

from dotenv import load_dotenv
from pymongo import MongoClient

load_dotenv()

DB_NAME = "hospital_privacy"
ROLE_USERS = ["clinician", "analyst", "researcher"]   # user names; each has its own role "<name>_role"


def env(name):
    """Read one setting from .env and stop with a clear message if it is missing."""
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"{name} is not set in .env")
    return value


def no_login_db():
    """Connection without a login (only works for setup before auth is on, or to test that auth refuses it)."""
    return MongoClient(env("MONGO_URI"), serverSelectionTimeoutMS=5000)[DB_NAME]


def admin_db():
    """hospital_privacy as the admin user."""
    client = MongoClient(env("MONGO_URI"), username=env("MONGO_ADMIN_USER"),
                         password=env("MONGO_ADMIN_PASSWORD"), authSource="admin",
                         serverSelectionTimeoutMS=5000)
    return client[DB_NAME]


def user_db(user, password=None):
    """hospital_privacy as one of the read-only users (password from .env unless given, e.g. a wrong one in T15)."""
    if password is None:
        password = env(f"MONGO_{user.upper()}_PASSWORD")
    client = MongoClient(env("MONGO_URI"), username=user, password=password, authSource=DB_NAME,
                         serverSelectionTimeoutMS=5000)
    return client[DB_NAME]
