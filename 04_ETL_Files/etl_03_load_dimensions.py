"""
etl_03_load_dimensions.py
ETL STEP 3a  ->  LOAD THE DIMENSIONS  (clean data -> dim_* tables)

Order matters: dimensions MUST be loaded before facts, because every fact
row points (foreign key) to a dimension row that has to exist already.

What it does
  1. Reads the clean files made by step 2 (clean_data/*.csv).
  2. Checks that the small pre-filled dimensions (department, user type,
     time slot, room) contain every value the clean data needs.
  3. Loads dim_date    -> a full calendar (every day of every year used)
            dim_student -> all students, with a MASKED copy of the ID
            dim_book    -> each distinct book (ISBN + category)
            dim_digital_resource -> each distinct title + type
  4. Verifies that every value needed by the facts now exists (coverage).

Safe to re-run: INSERT IGNORE / ON DUPLICATE KEY never create duplicates.

Run:  python etl_03_load_dimensions.py
"""
import os
import re
import sys
from datetime import date, timedelta

import pandas as pd
import pymysql

import etl_config as cfg

CLEAN_DIR = os.path.join(cfg.BASE_DIR, "clean_data")

# Fixed English names (we avoid the computer's language settings)
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday",
             "Friday", "Saturday", "Sunday"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


# =====================================================================
# PURE FUNCTIONS (no database needed, easy to test and to explain)
# =====================================================================
def date_to_key(d):
    """date(2024, 3, 15) -> 20240315  (readable surrogate key)."""
    return d.year * 10000 + d.month * 100 + d.day


def mask_student_id(student_id):
    """DATA MASKING: 'STU-2024-201' -> 'STU-****-201' (hide the year part)."""
    return re.sub(r"-(\d{4})-", "-****-", student_id)


def build_date_rows(first, last):
    """One row for every day from 1 Jan of first's year to 31 Dec of last's year."""
    day = date(first.year, 1, 1)
    end = date(last.year, 12, 31)
    rows = []
    while day <= end:
        weekday = day.isoweekday()                       # 1 = Monday ... 7 = Sunday
        day_of_year = day.timetuple().tm_yday
        rows.append((
            date_to_key(day), day.isoformat(), day.day,
            DAY_NAMES[weekday - 1], weekday,
            (day_of_year - 1) // 7 + 1,                  # week 1..53 counted from 1 Jan
            day.month, MONTH_NAMES[day.month - 1],
            (day.month - 1) // 3 + 1, day.year,
            1 if weekday >= 6 else 0,
        ))
        day += timedelta(days=1)
    return rows


def to_date(text):
    return date.fromisoformat(text)


# =====================================================================
# DATABASE HELPERS
# =====================================================================
def fetch_set(conn, sql):
    """Run a SELECT and return its rows as a set of tuples."""
    with conn.cursor() as cur:
        cur.execute(sql)
        return set(cur.fetchall())


def count_rows(conn, table):
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        return cur.fetchone()[0]


def read_clean_files():
    books = pd.read_csv(os.path.join(CLEAN_DIR, "clean_book_loans.csv"), dtype=str)
    digital = pd.read_csv(os.path.join(CLEAN_DIR, "clean_digital.csv"), dtype=str)
    rooms = pd.read_csv(os.path.join(CLEAN_DIR, "clean_rooms.csv"), dtype=str)
    return books, digital, rooms


def main():
    print("=== ETL STEP 3a: LOAD DIMENSIONS ===\n")
    if not os.path.exists(os.path.join(CLEAN_DIR, "clean_book_loans.csv")):
        print("Clean files not found. Run etl_02_transform.py first.")
        sys.exit(1)

    books, digital, rooms = read_clean_files()
    conn = pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
                           password=cfg.DB_PASSWORD, database=cfg.DB_NAME,
                           charset="utf8mb4")
    try:
        # ---- 1. Pre-filled dimensions must cover everything the data needs
        print("Check 1: pre-filled dimensions cover all clean values")
        checks = [
            ("dim_department", "SELECT department_name FROM dim_department",
             set(books["department"]) | set(digital["department"]) | set(rooms["department"])),
            ("dim_user_type", "SELECT user_type_name FROM dim_user_type",
             set(digital["user_type"])),
            ("dim_time_slot", "SELECT slot_name FROM dim_time_slot",
             set(rooms["time_slot"])),
            ("dim_room", "SELECT room_number FROM dim_room",
             set(rooms["room_number"])),
        ]
        problem = False
        for table, sql, needed in checks:
            have = {row[0] for row in fetch_set(conn, sql)}
            missing = needed - have
            problem = problem or bool(missing)
            print(f"  {table:<16} needs {len(needed):>2} values, missing: "
                  f"{sorted(missing) if missing else 'none'}")
        if problem:
            print("\nA pre-filled dimension lacks a value. Fix before loading facts.")
            sys.exit(1)

        # ---- 2. dim_date: full calendar
        all_dates = (set(books["checkout_date"]) | set(books["return_date"].dropna())
                     | set(digital["download_date"]) | set(rooms["booking_date"]))
        first, last = to_date(min(all_dates)), to_date(max(all_dates))
        date_rows = build_date_rows(first, last)

        # ---- 3. dim_student: all students in the master + any seen in facts
        with conn.cursor() as cur:
            cur.execute("SELECT StudentID, Level FROM stg_student_master")
            master = {sid.strip().upper(): (lvl or "Unknown") for sid, lvl in cur.fetchall()}
        used = (set(books["student_id"]) | set(rooms["student_id"])) - {"UNKNOWN"}
        extra = used - set(master)
        if extra:
            print(f"\nWarning: {len(extra)} student IDs are not in the master "
                  f"list; level set to 'Unknown'.")
        student_rows = [(sid, mask_student_id(sid), lvl) for sid, lvl in master.items()]
        student_rows += [(sid, mask_student_id(sid), "Unknown") for sid in sorted(extra)]

        # ---- 4. dim_book and dim_digital_resource
        book_rows = sorted(set(zip(books["book_isbn"], books["book_category"])))
        resource_rows = sorted(set(zip(digital["resource_title"], digital["resource_type"])))

        # ---- 5. LOAD (one transaction: all or nothing)
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT IGNORE INTO dim_date (date_key, full_date, day_of_month, "
                "day_name, day_of_week, week_of_year, month_num, month_name, "
                "quarter_num, calendar_year, is_weekend) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", date_rows)
            cur.executemany(
                "INSERT INTO dim_student (student_id, student_id_masked, student_level) "
                "VALUES (%s,%s,%s) ON DUPLICATE KEY UPDATE "
                "student_id_masked = VALUES(student_id_masked), "
                "student_level = VALUES(student_level)", student_rows)
            cur.executemany(
                "INSERT IGNORE INTO dim_book (book_isbn, book_category) "
                "VALUES (%s,%s)", book_rows)
            cur.executemany(
                "INSERT IGNORE INTO dim_digital_resource (resource_title, resource_type) "
                "VALUES (%s,%s)", resource_rows)
        conn.commit()

        # ---- 6. Verify coverage of the loaded dimensions
        print("\nCheck 2: every value the facts will need now exists")
        needed_dates = {date_to_key(to_date(d)) for d in all_dates}
        verify = [
            ("dim_date", "SELECT date_key FROM dim_date", needed_dates),
            ("dim_student", "SELECT student_id FROM dim_student", used),
            ("dim_book", "SELECT book_isbn, book_category FROM dim_book",
             set(book_rows)),
            ("dim_digital_resource",
             "SELECT resource_title, resource_type FROM dim_digital_resource",
             set(resource_rows)),
        ]
        ok = True
        print(f"  {'dimension':<22}{'rows now':>10}{'needed':>9}{'missing':>9}")
        for table, sql, needed in verify:
            have = fetch_set(conn, sql)
            have = {r[0] if len(r) == 1 else r for r in have}
            missing = needed - have
            ok = ok and not missing
            print(f"  {table:<22}{count_rows(conn, table):>10}{len(needed):>9}{len(missing):>9}")

        print(f"\n  Calendar built: {first.year}-01-01 to {last.year}-12-31 "
              f"({len(date_rows)} days)")
        print(f"  Masking example: STU-2024-201 -> {mask_student_id('STU-2024-201')}")
        print("\nRESULT:", "PASSED - dimensions ready for the facts." if ok
              else "FAILED - some needed values are missing.")
    except Exception as err:
        conn.rollback()
        print("\nLOAD FAILED:", err)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
