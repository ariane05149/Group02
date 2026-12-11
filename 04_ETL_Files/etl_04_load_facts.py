"""
etl_04_load_facts.py
ETL STEP 3b  ->  LOAD THE FACTS  (clean data -> fact_* tables)

What it does
  1. Reads the clean files (step 2) and the dimension keys (step 3a).
  2. Replaces each text value by its surrogate key
        "Engineering" -> department_key 2,  "R301" -> room_key 7 ...
     (this "key lookup" is what turns clean rows into star-schema rows)
  3. Loads fact_book_loan, fact_digital_download, fact_room_booking.
  4. RECONCILES: compares row counts and CONTROL TOTALS between the clean
     files and the warehouse, to prove nothing was lost or doubled.

Load strategy (documented decision)
  * Loans and room bookings have a unique source ID, so they are loaded
    INCREMENTALLY: INSERT IGNORE skips IDs that already exist. Running the
    script again with the same data changes nothing (idempotent), and a new
    month's file would add only the new IDs.
  * Digital usage has NO unique ID, so duplicates could not be detected.
    It is therefore REFRESHED completely each run (truncate + reload).

Run:  python etl_04_load_facts.py
"""
import os
import sys

import pandas as pd
import pymysql

import etl_config as cfg

CLEAN_DIR = os.path.join(cfg.BASE_DIR, "clean_data")
UNKNOWN_KEY = -1          # the "Unknown / Not applicable" row in each dimension


# =====================================================================
# SMALL HELPERS
# =====================================================================
def date_key(iso_text):
    """'2024-03-15' -> 20240315; missing date -> -1 (Not applicable)."""
    if iso_text is None or (not isinstance(iso_text, str) and pd.isna(iso_text)):
        return UNKNOWN_KEY
    return int(iso_text.replace("-", ""))


def int_or_none(value):
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    return int(float(value))


def key_map(conn, sql):
    """Run 'SELECT key, name...' and return {name(s): key}."""
    with conn.cursor() as cur:
        cur.execute(sql)
        out = {}
        for row in cur.fetchall():
            out[row[1] if len(row) == 2 else tuple(row[1:])] = row[0]
        return out


def lookup(mapping, value, what):
    """Find a key; stop with a clear message if the dimension lacks it."""
    try:
        return mapping[value]
    except KeyError:
        raise KeyError(f"{what}: '{value}' not found in its dimension. "
                       f"Run etl_03_load_dimensions.py first.")


def count_and_sum(conn, table, column):
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*), COALESCE(SUM({column}), 0) FROM {table}")
        n, total = cur.fetchone()
        return int(n), float(total)


# =====================================================================
# MAIN
# =====================================================================
def main():
    print("=== ETL STEP 3b: LOAD FACTS ===\n")
    path = os.path.join(CLEAN_DIR, "clean_book_loans.csv")
    if not os.path.exists(path):
        print("Clean files not found. Run etl_02_transform.py first.")
        sys.exit(1)

    books = pd.read_csv(path, dtype=str)
    digital = pd.read_csv(os.path.join(CLEAN_DIR, "clean_digital.csv"), dtype=str)
    rooms = pd.read_csv(os.path.join(CLEAN_DIR, "clean_rooms.csv"), dtype=str)

    conn = pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
                           password=cfg.DB_PASSWORD, database=cfg.DB_NAME,
                           charset="utf8mb4")
    try:
        # ---- 1. Fetch every dimension's keys
        students = key_map(conn, "SELECT student_key, student_id FROM dim_student")
        depts = key_map(conn, "SELECT department_key, department_name FROM dim_department")
        book_keys = key_map(conn, "SELECT book_key, book_isbn, book_category FROM dim_book")
        resources = key_map(conn, "SELECT resource_key, resource_title, resource_type "
                                  "FROM dim_digital_resource")
        user_types = key_map(conn, "SELECT user_type_key, user_type_name FROM dim_user_type")
        rooms_dim = key_map(conn, "SELECT room_key, room_number FROM dim_room")
        slots = key_map(conn, "SELECT time_slot_key, slot_name FROM dim_time_slot")
        with conn.cursor() as cur:
            cur.execute("SELECT date_key FROM dim_date")
            valid_dates = {r[0] for r in cur.fetchall()}

        def checked_date(iso_text):
            k = date_key(iso_text)
            if k not in valid_dates:
                raise KeyError(f"date: {iso_text} not in dim_date. "
                               f"Run etl_03_load_dimensions.py first.")
            return k

        # ---- 2. Build the fact rows (text -> keys)
        loan_rows = [(
            int(r.transaction_id), checked_date(r.checkout_date),
            checked_date(r.return_date if isinstance(r.return_date, str) else None),
            lookup(students, r.student_id, "student"),
            lookup(book_keys, (r.book_isbn, r.book_category), "book"),
            lookup(depts, r.department, "department"),
            1, int_or_none(r.loan_days), int(r.is_returned),
        ) for r in books.itertuples(index=False)]

        download_rows = [(
            checked_date(r.download_date),
            lookup(resources, (r.resource_title, r.resource_type), "resource"),
            lookup(user_types, r.user_type, "user type"),
            lookup(depts, r.department, "department"),
            int(r.download_count), int_or_none(r.duration_minutes),
            int(r.is_duration_missing),
        ) for r in digital.itertuples(index=False)]

        booking_rows = [(
            int(r.booking_id), checked_date(r.booking_date),
            lookup(students, r.student_id, "student"),
            lookup(rooms_dim, r.room_number, "room"),
            lookup(slots, r.time_slot, "time slot"),
            lookup(depts, r.department, "department"),
            r.purpose, 1, float(r.duration_hours),
        ) for r in rooms.itertuples(index=False)]

        # ---- 3. Load (each table in one transaction: all or nothing)
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT IGNORE INTO fact_book_loan (transaction_id, checkout_date_key, "
                "return_date_key, student_key, book_key, department_key, loan_count, "
                "loan_days, is_returned) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", loan_rows)
        conn.commit()

        with conn.cursor() as cur:
            cur.execute("TRUNCATE TABLE fact_digital_download")   # full refresh
            cur.executemany(
                "INSERT INTO fact_digital_download (date_key, resource_key, user_type_key, "
                "department_key, download_count, duration_minutes, is_duration_missing) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)", download_rows)
        conn.commit()

        with conn.cursor() as cur:
            cur.executemany(
                "INSERT IGNORE INTO fact_room_booking (booking_id, date_key, student_key, "
                "room_key, time_slot_key, department_key, purpose, booking_count, "
                "duration_hours) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", booking_rows)
        conn.commit()

        # ---- 4. Reconcile: row counts AND control totals
        checks = [
            ("fact_book_loan", "loan_days",
             len(books), float(pd.to_numeric(books["loan_days"]).sum())),
            ("fact_digital_download", "download_count",
             len(digital), float(pd.to_numeric(digital["download_count"]).sum())),
            ("fact_room_booking", "duration_hours",
             len(rooms), round(float(pd.to_numeric(rooms["duration_hours"]).sum()), 1)),
        ]
        print(f"{'fact table':<24}{'rows clean':>11}{'rows DW':>9}"
              f"{'total clean':>13}{'total DW':>10}  check")
        print("-" * 76)
        all_ok = True
        for table, column, clean_rows, clean_total in checks:
            n, total = count_and_sum(conn, table, column)
            ok = (n == clean_rows) and abs(total - clean_total) < 0.05
            all_ok = all_ok and ok
            print(f"{table:<24}{clean_rows:>11}{n:>9}{clean_total:>13,.1f}"
                  f"{total:>10,.1f}  {'OK' if ok else 'MISMATCH'}")
        print("\n(total = loan_days / download_count / duration_hours summed)")
        print("RECONCILIATION:", "PASSED - warehouse matches the clean data."
              if all_ok else "FAILED - investigate before using the warehouse.")
    except Exception as err:
        conn.rollback()
        print("\nLOAD FAILED:", err)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
