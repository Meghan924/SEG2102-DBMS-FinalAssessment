import os
from dotenv import load_dotenv
from pymongo import MongoClient
import mysql.connector

load_dotenv()

# MongoDB
mongo = MongoClient(os.getenv("MONGO_URI"), serverSelectionTimeoutMS=5000)
print("MongoDB version:", mongo.server_info()["version"])

# MySQL
conn = mysql.connector.connect(
    host=os.getenv("MYSQL_HOST"),
    user=os.getenv("MYSQL_USER"),
    password=os.getenv("MYSQL_PASSWORD"),
)
cur = conn.cursor()
cur.execute("SELECT VERSION()")
print("MySQL version:", cur.fetchone()[0])
cur.execute("CREATE DATABASE IF NOT EXISTS hospital_privacy")
print("MySQL database hospital_privacy is ready")
conn.close()