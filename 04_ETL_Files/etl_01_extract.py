"""
etl_01_extract.py
ETL STEP 1 of 3  ->  EXTRACT  (raw files -> staging tables)

What it does
  1. Reads the 4 source files (3 sources + student master).
  2. Copies them into the stg_* tables EXACTLY as they are.
     NOTHING is cleaned here. Messy stays messy. That is the point:
     staging is the untouched "raw copy" (audit trail).
  3. Checks that rows read from the file = rows stored in the database.

Safe to re-run: each staging table is emptied (TRUNCATE) before loading,
so running twice never doubles the data.

Run:  python etl_01_extract.py
"""
import os
import sys

import pandas as pd
import pymysql

import etl_config as cfg


def read_sources():
    """EXTRACT: read every source into a pandas DataFrame, all as text."""
    src = cfg.SOURCE_DIR

    # dtype=str -> read EVERYTHING as text, so pandas does not guess types
    # (it would turn "01/15/2024" or "1,200" into wrong values).
    books = pd.read_csv(os.path.join(src, "book_transactions.csv"), dtype=str)
    rooms = pd.read_csv(os.path.join(src, "room_bookings.csv"), dtype=str)
    master = pd.read_csv(os.path.join(src, "student_master.csv"), dtype=str)

    # The Excel file has 3 sheets, each with its own date format.
    # We remember which sheet each row came from (needed to parse dates).
    sheets = pd.read_excel(os.path.join(src, "digital_usage.xlsx"),
                           sheet_name=None, dtype=str)
    parts = []
    for sheet_name, df in sheets.items():
        df = df.copy()
        df["source_sheet"] = sheet_name
        parts.append(df)
    digital = pd.concat(parts, ignore_index=True)

    return books, digital, rooms, master


def to_db_rows(df, columns):
    """Turn a DataFrame into a list of tuples; empty cells become None (NULL)."""
    clean = df[columns].astype(object).where(df[columns].notna(), None)
    return [tuple(row) for row in clean.itertuples(index=False, name=None)]


def load_staging(conn, table, df, columns):
    """LOAD raw rows into one staging table. Returns number of rows inserted."""
    rows = to_db_rows(df, columns)
    col_sql = ", ".join(f"`{c}`" for c in columns)
    marks = ", ".join(["%s"] * len(columns))
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE TABLE {table}")          # start from empty
        cur.executemany(
            f"INSERT INTO {table} ({col_sql}) VALUES ({marks})", rows)
    conn.commit()
    return len(rows)


def count_rows(conn, table):
    with conn.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        return cur.fetchone()[0]


def main():
    print("=== ETL STEP 1: EXTRACT (files -> staging) ===\n")

    books, digital, rooms, master = read_sources()

    # (staging table, DataFrame, columns to copy, friendly name)
    jobs = [
        ("stg_book_transactions", books,
         ["TransactionID", "StudentID", "BookISBN", "CheckoutDate",
          "ReturnDate", "Department", "BookCategory"], "book_transactions.csv"),
        ("stg_digital_usage", digital,
         ["source_sheet", "Date", "UserType", "ResourceType", "ResourceTitle",
          "Faculty", "DownloadCount", "Duration_Minutes"], "digital_usage.xlsx"),
        ("stg_room_bookings", rooms,
         ["BookingID", "RoomNumber", "BookingDate", "TimeSlot", "StudentID",
          "DurationHours", "Purpose"], "room_bookings.csv"),
        ("stg_student_master", master,
         ["StudentID", "Department", "Level"], "student_master.csv"),
    ]

    conn = pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT,
                           user=cfg.DB_USER, password=cfg.DB_PASSWORD,
                           database=cfg.DB_NAME, charset="utf8mb4")
    all_ok = True
    try:
        print(f"{'source file':<24}{'rows in file':>14}{'rows in staging':>18}  check")
        print("-" * 66)
        for table, df, cols, label in jobs:
            load_staging(conn, table, df, cols)
            in_db = count_rows(conn, table)
            ok = (in_db == len(df))
            all_ok = all_ok and ok
            print(f"{label:<24}{len(df):>14}{in_db:>18}  {'OK' if ok else 'MISMATCH'}")
    except Exception as err:
        conn.rollback()
        print("\nEXTRACT FAILED:", err)
        sys.exit(1)
    finally:
        conn.close()

    print("\nRECONCILIATION:", "PASSED - nothing lost." if all_ok
          else "FAILED - investigate before continuing.")


if __name__ == "__main__":
    main()
