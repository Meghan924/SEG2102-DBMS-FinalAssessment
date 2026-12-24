"""Shared MySQL connections (Member B, MySQL baseline).

All logins come from .env through python-dotenv; nothing secret is written in code.
.env names used:
    MYSQL_HOST                 server address
    MYSQL_PORT                 server port (optional, 3306 if left out)
    MYSQL_USER, MYSQL_PASSWORD root login, used only by mysql/mysql_create_admin.py
    MYSQL_ADMIN_USER           admin login for everything else (created by mysql/mysql_create_admin.py)
    MYSQL_ADMIN_PASSWORD
    MYSQL_CLINICIAN_PASSWORD   passwords of the three read-only users (created by mysql/mysql_setup_roles.py)
    MYSQL_ANALYST_PASSWORD
    MYSQL_RESEARCHER_PASSWORD
"""

import os
from pathlib import Path

import mysql.connector
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB_NAME = "hospital_privacy"
ROLE_USERS = ["clinician", "analyst", "researcher"]   # user names; each has its own role "<name>_role"
PORT = int(os.getenv("MYSQL_PORT") or 3306)
ACCOUNT_HOST = "localhost"                            # every account can only log in from this machine
# autocommit: every statement is its own transaction, so an idle connection never keeps a lock on a table
AUTOCOMMIT = True


def env(name):
    """Read one setting from .env and stop with a clear message if it is missing."""
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"{name} is not set in .env")
    return value


def root_conn():
    """root login, only for creating the admin user."""
    return mysql.connector.connect(host=env("MYSQL_HOST"), port=PORT, user=env("MYSQL_USER"),
                                   password=env("MYSQL_PASSWORD"), autocommit=AUTOCOMMIT)


def admin_conn():
    """hospital_privacy as the admin user."""
    return mysql.connector.connect(host=env("MYSQL_HOST"), port=PORT, user=env("MYSQL_ADMIN_USER"),
                                   password=env("MYSQL_ADMIN_PASSWORD"), database=DB_NAME,
                                   autocommit=AUTOCOMMIT)


def user_conn(user, password=None):
    """hospital_privacy as one of the read-only users (password from .env unless given, e.g. a wrong one in T15)."""
    if password is None:
        password = env(f"MYSQL_{user.upper()}_PASSWORD")
    return mysql.connector.connect(host=env("MYSQL_HOST"), port=PORT, user=user, password=password,
                                   database=DB_NAME, autocommit=AUTOCOMMIT)
