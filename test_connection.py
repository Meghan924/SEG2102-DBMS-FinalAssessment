"""Check that both databases can be reached with the logins in .env (setup step 7 in the README)."""

import os
from dotenv import load_dotenv
from pymongo import MongoClient
import mysql.connector

load_dotenv()

# MongoDB (auth is on, so log in as the admin user; see mongodb/connect.py)
mongo = MongoClient(os.getenv("MONGO_URI"), username=os.getenv("MONGO_ADMIN_USER"),
                    password=os.getenv("MONGO_ADMIN_PASSWORD"), authSource="admin",
                    serverSelectionTimeoutMS=5000)
print("MongoDB version:", mongo.server_info()["version"])

# MySQL
conn = mysql.connector.connect(
    host=os.getenv("MYSQL_HOST"),
    port=int(os.getenv("MYSQL_PORT") or 3306),
    user=os.getenv("MYSQL_USER"),
    password=os.getenv("MYSQL_PASSWORD"),
)
cur = conn.cursor()
cur.execute("SELECT VERSION()")
print("MySQL version:", cur.fetchone()[0])
cur.execute("CREATE DATABASE IF NOT EXISTS hospital_privacy")
print("MySQL database hospital_privacy is ready")
conn.close()
