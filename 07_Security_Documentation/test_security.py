"""
test_security.py
Logs in as EACH database user and PROVES what the role can and cannot do.
This is your evidence for the RBAC document and for the live demo.

Run security_setup.sql first (as root), then:
    python test_security.py

Result: PASS / FAIL for each test, also saved to security_test_results.txt
"""
import os
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "04_ETL_Files"))
try:
    import etl_config as cfg
except ImportError:
    print("Cannot find etl_config.py. Folders 04_ETL_Files and "
          "07_Security_Documentation must be side by side.")
    sys.exit(1)
import pymysql

USERS = {
    "admin":   ("lib_admin", "LibAdmin2026x"),
    "analyst": ("lib_analyst", "LibAnalyst2026x"),
    "eng":     ("head_engineering", "HeadEng2026x"),
    "bus":     ("head_business", "HeadBus2026x"),
}
# MariaDB error codes that mean "you are not allowed"
DENIED = {1044, 1142, 1143, 1370, 1227, 1356}

_connections = {}
results = []


def query(who, sql):
    if who not in _connections:
        user, password = USERS[who]
        _connections[who] = pymysql.connect(
            host=cfg.DB_HOST, port=cfg.DB_PORT, user=user, password=password,
            database=cfg.DB_NAME, charset="utf8mb4")
    conn = _connections[who]
    try:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()
    finally:
        conn.rollback()          # never keep any change made by a test


def record(name, passed, detail):
    results.append((name, passed, detail))
    print(f"{'PASS' if passed else 'FAIL'}  {name}\n      {detail}")


def expect_ok(name, who, sql, check, describe):
    try:
        rows = query(who, sql)
        record(name, bool(check(rows)), describe(rows))
    except pymysql.MySQLError as err:
        record(name, False, f"unexpected error: {err.args}")


def expect_denied(name, who, sql):
    try:
        query(who, sql)
        record(name, False, "the query WORKED but it should have been blocked!")
    except pymysql.MySQLError as err:
        code = err.args[0] if err.args else None
        if code in DENIED:
            record(name, True, f"blocked by the database (error {code})")
        else:
            record(name, False, f"failed for another reason: {err.args}")


def main():
    print("=== Security tests ===\n")

    print("--- ADMIN: full access ---")
    expect_ok("Admin can read raw staging data", "admin",
              "SELECT COUNT(*) FROM stg_book_transactions",
              lambda r: r[0][0] > 0, lambda r: f"{r[0][0]} raw rows visible")
    expect_ok("Admin can see REAL student IDs", "admin",
              "SELECT student_id FROM dim_student WHERE student_key = 1",
              lambda r: r and "*" not in r[0][0], lambda r: f"sees {r[0][0]}")

    print("\n--- ANALYST: read-only, masked ---")
    expect_ok("Analyst can read all fact data", "analyst",
              "SELECT COUNT(*) FROM fact_book_loan",
              lambda r: r[0][0] > 0, lambda r: f"{r[0][0]} loans visible")
    expect_ok("Analyst sees MASKED student IDs in the secure view", "analyst",
              "SELECT student FROM sv_room_bookings WHERE student <> 'UNKNOWN' LIMIT 1",
              lambda r: r and "****" in r[0][0], lambda r: f"sees {r[0][0]}")
    expect_ok("Analyst can read the masked ID column", "analyst",
              "SELECT student_id_masked FROM dim_student LIMIT 1",
              lambda r: len(r) == 1, lambda r: f"sees {r[0][0]}")
    expect_denied("Analyst CANNOT read real student IDs", "analyst",
                  "SELECT student_id FROM dim_student LIMIT 1")
    expect_denied("Analyst CANNOT write data", "analyst",
                  "INSERT INTO dim_room (room_number, floor_number) VALUES ('R999', 9)")
    expect_denied("Analyst CANNOT read raw staging data", "analyst",
                  "SELECT COUNT(*) FROM stg_book_transactions")

    print("\n--- DEPARTMENT HEADS: only their own department ---")
    expect_ok("Engineering head sees ONLY Engineering loans", "eng",
              "SELECT DISTINCT department_name FROM dh_book_loans",
              lambda r: {x[0] for x in r} == {"Engineering"},
              lambda r: f"departments visible: {sorted(x[0] for x in r)}")
    try:
        expected = query("admin",
                         "SELECT COUNT(*) FROM fact_book_loan f JOIN dim_department d "
                         "ON d.department_key = f.department_key "
                         "WHERE d.department_name = 'Engineering'")[0][0]
        seen = query("eng", "SELECT COUNT(*) FROM dh_book_loans")[0][0]
        record("Engineering head sees ALL (and only) Engineering rows",
               expected == seen, f"admin counts {expected}, the head sees {seen}")
    except pymysql.MySQLError as err:
        record("Engineering head sees ALL (and only) Engineering rows", False,
               f"unexpected error: {err.args}")
    expect_denied("Engineering head CANNOT read the base fact table", "eng",
                  "SELECT COUNT(*) FROM fact_book_loan")
    expect_ok("Business head sees ONLY Business loans", "bus",
              "SELECT DISTINCT department_name FROM dh_book_loans",
              lambda r: {x[0] for x in r} == {"Business"},
              lambda r: f"departments visible: {sorted(x[0] for x in r)}")
    expect_ok("Business head sees ONLY Business downloads", "bus",
              "SELECT DISTINCT department_name FROM dh_digital_downloads",
              lambda r: {x[0] for x in r} == {"Business"},
              lambda r: f"departments visible: {sorted(x[0] for x in r)}")

    for conn in _connections.values():
        conn.close()

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n=== {passed} of {len(results)} tests passed ===")
    out = os.path.join(HERE, "security_test_results.txt")
    with open(out, "w", encoding="utf-8") as f:
        f.write(f"Security test results - {datetime.now():%Y-%m-%d %H:%M}\n\n")
        for name, ok, detail in results:
            f.write(f"{'PASS' if ok else 'FAIL'}  {name}\n      {detail}\n")
        f.write(f"\n{passed} of {len(results)} tests passed\n")
    print("Saved:", out)


if __name__ == "__main__":
    main()
