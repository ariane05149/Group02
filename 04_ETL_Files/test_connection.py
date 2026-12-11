"""
test_connection.py
ETL Step 3.1: prove that Python can talk to the library_dw database
and can find the source files.
Run:  python test_connection.py
"""
import os

import pymysql

import etl_config as cfg

print("--- 1. Checking source files ---")
for name in ["book_transactions.csv", "digital_usage.xlsx",
             "room_bookings.csv", "student_master.csv"]:
    path = os.path.join(cfg.SOURCE_DIR, name)
    print(("FOUND   " if os.path.exists(path) else "MISSING ") + path)

print("\n--- 2. Connecting to the database ---")
try:
    conn = pymysql.connect(
        host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
        password=cfg.DB_PASSWORD, database=cfg.DB_NAME, charset="utf8mb4",
    )
except Exception as err:
    print("CONNECTION FAILED:", err)
    print("Hints: Is MySQL green in the XAMPP Control Panel? "
          "Is the password in etl_config.py correct?")
    raise SystemExit(1)

with conn.cursor() as cur:
    cur.execute("SELECT VERSION()")
    print("Connected! Server version:", cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = %s", (cfg.DB_NAME,))
    print("Tables in", cfg.DB_NAME, ":", cur.fetchone()[0], "(expected 16)")
conn.close()
print("\nAll good. Ready for the ETL.")