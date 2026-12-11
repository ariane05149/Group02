"""
etl_02_transform.py
ETL STEP 2 of 3  ->  TRANSFORM  (staging tables -> clean data files)

What it does
  1. Reads the RAW rows from the staging tables (filled by step 1).
  2. Applies the cleaning rules R01..R20 (see the RULES section below).
  3. Logs every rejected / repaired row into the table etl_error_log
     and into error_log_sample.txt.
  4. Saves the CLEAN data to the folder clean_data/ (CSV files).
  5. Measures BEFORE vs AFTER quality -> clean_data/data_quality_metrics.csv
     (this becomes your Data Quality Report).

It does NOT touch the dimension / fact tables. Loading is step 3.
Safe to re-run: the error log is emptied first and files are overwritten.

Run:  python etl_02_transform.py
"""
import os
import re
import sys
from collections import Counter
from datetime import datetime

import pandas as pd
import pymysql

import etl_config as cfg

OUT_DIR = os.path.join(cfg.BASE_DIR, "clean_data")

# =====================================================================
# LOOKUP TABLES  (all "knowledge" about the messy formats lives here,
# so if a source changes its format we edit ONE place)
# =====================================================================
DEPARTMENT_VARIANTS = {
    "Computer Science": ["CS", "Computer Science", "CompSci", "comp sci"],
    "Engineering":      ["ENG", "Engineering", "Engr", "engineering"],
    "Business":         ["BUS", "Business", "Biz Admin", "Business Admin"],
    "Medicine":         ["MED", "Medicine", "Med", "Medical Sciences"],
    "Education":        ["EDU", "Education", "Educ"],
    "Law":              ["LAW", "Law", "Legal Studies"],
}
# variant (lower case) -> standard name
DEPT_MAP = {v.lower(): std
            for std, variants in DEPARTMENT_VARIANTS.items() for v in variants}

RESOURCE_MAP = {"e-book": "E-book", "ebook": "E-book",
                "journal": "Journal", "article": "Article"}

USER_MAP = {"student": "Student", "grad student": "Graduate Student",
            "graduate student": "Graduate Student",
            "staff": "Staff", "faculty": "Faculty"}

SLOT_MAP = {"morning": "Morning", "am": "Morning", "8am-10am": "Morning",
            "afternoon": "Afternoon", "pm": "Afternoon", "1pm-3pm": "Afternoon",
            "evening": "Evening", "eve": "Evening", "5pm-7pm": "Evening"}

VALID_ROOMS = {"R101", "R102", "R103", "R201", "R202", "R203", "R301"}

# Date formats, as Python "strptime" patterns.
# NOTE: month names (%b) need an English computer language setting.
BOOK_DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y"]
ROOM_DATE_FORMATS = ["%Y-%m-%d", "%d-%b-%Y"]
# Digital: each SHEET has ONE known format. We never guess, because
# "06/01/2024" can mean 6 January (day first) or 1 June (month first).
SHEET_DATE_FORMATS = {
    "Sheet_2023_US":  ["%m/%d/%Y"],     # month / day / year
    "Sheet_2024_ISO": ["%Y-%d-%m"],     # year - DAY - MONTH (the trap!)
    "Sheet_Legacy":   ["%b %d, %Y"],    # Jan 15, 2024
}


# =====================================================================
# SMALL HELPERS
# =====================================================================
class ErrorLog:
    """Collects every rejected / repaired row."""

    def __init__(self):
        self.items = []

    def add(self, source, row_id, rule, raw_value, action):
        self.items.append((str(source), str(row_id)[:30], str(rule)[:60],
                           str(raw_value)[:100], str(action)[:100]))


def clean_text(value):
    """Trim spaces; return None for empty / missing values."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    text = str(value).strip()
    return text if text else None


def parse_date(text, formats):
    """Try each known format; return a date or None (never guess)."""
    if text is None:
        return None
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def pattern_of(text):
    """'2024-01-15' -> '9999-99-99'  (used to count distinct formats)."""
    return re.sub(r"[A-Za-z]", "A", re.sub(r"\d", "9", str(text)))


def count_patterns(series):
    return len({pattern_of(v) for v in series.dropna() if str(v).strip()})


# =====================================================================
# TRANSFORM: BOOKS   (rules R01 - R07)
# =====================================================================
def transform_books(raw, master, log):
    rows = []
    for r in raw.to_dict("records"):
        tid_text = clean_text(r["TransactionID"])
        try:
            tid = int(tid_text)
        except (TypeError, ValueError):
            log.add("books", tid_text, "R00_BAD_TRANSACTION_ID", tid_text, "row rejected")
            continue

        student = (clean_text(r["StudentID"]) or "").upper()
        isbn = clean_text(r["BookISBN"])
        if not student or not isbn:
            log.add("books", tid, "R00_MISSING_KEY_FIELD", f"{student}|{isbn}", "row rejected")
            continue
        category = clean_text(r["BookCategory"]) or "Unknown"

        # R01 + R05: department -> standard name, else look up student master
        dept_raw = clean_text(r["Department"])
        dept = DEPT_MAP.get(dept_raw.lower()) if dept_raw else None
        if dept is None:
            dept = master.get(student, {}).get("department")
            if dept:
                log.add("books", tid, "R05_DEPT_FILLED_FROM_MASTER",
                        dept_raw or "NULL", f"set to {dept}")
            else:
                dept = "Unknown"
                log.add("books", tid, "R05_DEPT_UNKNOWN",
                        dept_raw or "NULL", "set to Unknown")

        # R02: dates -> real dates
        checkout = parse_date(clean_text(r["CheckoutDate"]), BOOK_DATE_FORMATS)
        if checkout is None:
            log.add("books", tid, "R02_DATE_PARSE_FAILED",
                    r["CheckoutDate"], "row rejected")
            continue

        # R06: NULL return date = book still out (real information, keep it)
        ret_text = clean_text(r["ReturnDate"])
        ret = None
        if ret_text:
            ret = parse_date(ret_text, BOOK_DATE_FORMATS)
            if ret is None:
                log.add("books", tid, "R02_DATE_PARSE_FAILED", ret_text,
                        "treated as not returned")
            elif ret < checkout:                       # R07 validation
                log.add("books", tid, "R07_RETURN_BEFORE_CHECKOUT",
                        f"{checkout} -> {ret}", "row rejected")
                continue

        rows.append({
            "transaction_id": tid, "student_id": student, "book_isbn": isbn,
            "book_category": category, "department": dept,
            "checkout_date": checkout, "return_date": ret,
            "loan_days": (ret - checkout).days if ret else None,   # R07
            "is_returned": 1 if ret else 0,                        # R06
        })

    # R03 exact duplicates (same TransactionID) and
    # R04 logical duplicates (same student + book + checkout date)
    rows.sort(key=lambda x: x["transaction_id"])
    seen_ids, seen_business, kept = set(), set(), []
    for x in rows:
        if x["transaction_id"] in seen_ids:
            log.add("books", x["transaction_id"], "R03_EXACT_DUPLICATE",
                    x["transaction_id"], "removed")
            continue
        business_key = (x["student_id"], x["book_isbn"], x["checkout_date"])
        if business_key in seen_business:
            log.add("books", x["transaction_id"], "R04_LOGICAL_DUPLICATE",
                    "|".join(map(str, business_key)), "removed")
            continue
        seen_ids.add(x["transaction_id"])
        seen_business.add(business_key)
        kept.append(x)

    df = pd.DataFrame(kept)
    for col in ("checkout_date", "return_date"):
        df[col] = df[col].apply(lambda d: d.isoformat() if d else None)
    df["loan_days"] = df["loan_days"].astype("Int64")
    return df


# =====================================================================
# TRANSFORM: DIGITAL   (rules R08 - R13)
# =====================================================================
def transform_digital(raw, log):
    rows = []
    for i, r in enumerate(raw.to_dict("records"), start=1):
        sheet = clean_text(r["source_sheet"])
        rid = f"{sheet}:{i}"

        # R08: parse the date with the format of THIS sheet
        date = parse_date(clean_text(r["Date"]), SHEET_DATE_FORMATS.get(sheet, []))
        if date is None:
            log.add("digital", rid, "R08_DATE_PARSE_FAILED", r["Date"], "row rejected")
            continue

        # R09: resource type
        rtype_raw = clean_text(r["ResourceType"])
        rtype = RESOURCE_MAP.get(rtype_raw.lower()) if rtype_raw else None
        if rtype is None:
            log.add("digital", rid, "R09_RESOURCE_TYPE_UNMAPPED", rtype_raw, "row rejected")
            continue

        # R10: user type
        utype_raw = clean_text(r["UserType"])
        utype = USER_MAP.get(utype_raw.lower()) if utype_raw else None
        if utype is None:
            log.add("digital", rid, "R10_USER_TYPE_UNMAPPED", utype_raw, "set to Unknown")
            utype = "Unknown"

        # R11: faculty -> standard department
        fac_raw = clean_text(r["Faculty"])
        dept = DEPT_MAP.get(fac_raw.lower()) if fac_raw else None
        if dept is None:
            log.add("digital", rid, "R11_FACULTY_UNMAPPED", fac_raw, "set to Unknown")
            dept = "Unknown"

        # R12: "1,200" -> 1200
        count_text = clean_text(r["DownloadCount"])
        try:
            downloads = int((count_text or "").replace(",", ""))
            if downloads < 0:
                raise ValueError
        except ValueError:
            log.add("digital", rid, "R12_DOWNLOAD_COUNT_INVALID", count_text, "row rejected")
            continue

        # R13: missing duration -> keep NULL, add a flag (do not invent data)
        dur_text = clean_text(r["Duration_Minutes"])
        duration = None
        if dur_text:
            try:
                duration = int(float(dur_text))
                if duration < 0:
                    raise ValueError
            except ValueError:
                log.add("digital", rid, "R13_DURATION_INVALID", dur_text, "set to NULL")
                duration = None

        rows.append({
            "download_date": date.isoformat(), "user_type": utype,
            "resource_type": rtype,
            "resource_title": clean_text(r["ResourceTitle"]) or "Unknown",
            "department": dept, "download_count": downloads,
            "duration_minutes": duration,
            "is_duration_missing": 1 if duration is None else 0,
        })

    df = pd.DataFrame(rows)
    df["duration_minutes"] = df["duration_minutes"].astype("Int64")
    return df


# =====================================================================
# TRANSFORM: ROOMS   (rules R14 - R20)
# =====================================================================
def standardize_room(text):
    """R14: 'R-101', 'Room101', 'r101' -> 'R101'."""
    match = re.search(r"(\d{3})", text or "")
    if not match:
        return None
    room = "R" + match.group(1)
    return room if room in VALID_ROOMS else None


def transform_rooms(raw, master, log):
    rows = []
    for r in raw.to_dict("records"):
        bid_text = clean_text(r["BookingID"])
        try:
            bid = int(bid_text)
        except (TypeError, ValueError):
            log.add("rooms", bid_text, "R00_BAD_BOOKING_ID", bid_text, "row rejected")
            continue

        room = standardize_room(clean_text(r["RoomNumber"]))
        if room is None:
            log.add("rooms", bid, "R14_ROOM_UNMAPPED", r["RoomNumber"], "row rejected")
            continue

        date = parse_date(clean_text(r["BookingDate"]), ROOM_DATE_FORMATS)   # R19
        if date is None:
            log.add("rooms", bid, "R19_DATE_PARSE_FAILED", r["BookingDate"], "row rejected")
            continue

        slot_raw = clean_text(r["TimeSlot"])                                  # R15
        slot = SLOT_MAP.get(slot_raw.lower()) if slot_raw else None
        if slot is None:
            log.add("rooms", bid, "R15_TIME_SLOT_UNMAPPED", slot_raw, "set to Unknown")
            slot = "Unknown"

        hours_text = re.sub(r"[^0-9.]", "", clean_text(r["DurationHours"]) or "")  # R18
        try:
            hours = float(hours_text)
            if not 0 < hours <= 12:
                raise ValueError
        except ValueError:
            log.add("rooms", bid, "R18_DURATION_INVALID", r["DurationHours"], "row rejected")
            continue

        # R17 + R20: walk-ins -> Unknown student; department via student master
        student = (clean_text(r["StudentID"]) or "UNKNOWN").upper()
        if student == "UNKNOWN":
            dept = "Unknown"
        else:
            dept = master.get(student, {}).get("department")
            if dept is None:
                dept = "Unknown"
                log.add("rooms", bid, "R20_STUDENT_NOT_IN_MASTER", student, "department Unknown")

        rows.append({
            "booking_id": bid, "booking_date": date.isoformat(),
            "room_number": room, "time_slot": slot, "student_id": student,
            "department": dept, "purpose": clean_text(r["Purpose"]) or "Unknown",
            "duration_hours": hours,
        })

    # R16: duplicate BookingID (system errors) -> keep the first one
    rows.sort(key=lambda x: x["booking_id"])
    seen, kept = set(), []
    for x in rows:
        if x["booking_id"] in seen:
            log.add("rooms", x["booking_id"], "R16_DUPLICATE_BOOKING",
                    x["booking_id"], "removed")
            continue
        seen.add(x["booking_id"])
        kept.append(x)
    return pd.DataFrame(kept)


# =====================================================================
# BEFORE / AFTER QUALITY METRICS  (feeds the Data Quality Report)
# =====================================================================
def build_metrics(b_raw, d_raw, r_raw, b, d, r):
    def spell(series):
        return series.dropna().map(lambda v: str(v).strip()).nunique()

    m = []

    def add(source, metric, before, after, handling):
        m.append({"source": source, "metric": metric, "before": int(before),
                  "after": int(after), "handling": handling})

    # ---- books
    add("books", "Total rows", len(b_raw), len(b), "Duplicates removed, bad rows rejected")
    add("books", "Distinct department spellings", spell(b_raw["Department"]),
        b["department"].nunique(), "R01 mapped to 6 standard names")
    add("books", "Missing department", b_raw["Department"].isna().sum(),
        (b["department"] == "Unknown").sum(), "R05 filled from student master")
    add("books", "Repeated TransactionID", b_raw.duplicated("TransactionID").sum(),
        b.duplicated("transaction_id").sum(), "R03 removed")
    add("books", "Repeated student+book+date",
        b_raw.duplicated(["StudentID", "BookISBN", "CheckoutDate"]).sum(),
        b.duplicated(["student_id", "book_isbn", "checkout_date"]).sum(),
        "R03/R04 removed")
    add("books", "Distinct date formats",
        max(count_patterns(b_raw["CheckoutDate"]), count_patterns(b_raw["ReturnDate"])),
        count_patterns(b["checkout_date"]), "R02 converted to ISO 8601")
    add("books", "Missing ReturnDate (unflagged)", b_raw["ReturnDate"].isna().sum(),
        (b["return_date"].isna() & (b["is_returned"] == 1)).sum(),
        "R06 kept as NULL + is_returned = 0")

    # ---- digital
    add("digital", "Total rows", len(d_raw), len(d), "Bad rows rejected")
    add("digital", "Distinct faculty spellings", spell(d_raw["Faculty"]),
        d["department"].nunique(), "R11 mapped to standard departments")
    add("digital", "Distinct resource-type spellings", spell(d_raw["ResourceType"]),
        d["resource_type"].nunique(), "R09 standardized")
    add("digital", "Distinct user-type spellings", spell(d_raw["UserType"]),
        d["user_type"].nunique(), "R10 standardized")
    add("digital", "DownloadCount stored as text with commas",
        d_raw["DownloadCount"].astype(str).str.contains(",").sum(), 0,
        "R12 commas removed, cast to integer")
    add("digital", "Distinct date formats", count_patterns(d_raw["Date"]),
        count_patterns(d["download_date"]), "R08 parsed per sheet to ISO 8601")
    add("digital", "Missing Duration_Minutes (unflagged)",
        d_raw["Duration_Minutes"].isna().sum(),
        ((d["duration_minutes"].isna()) & (d["is_duration_missing"] == 0)).sum(),
        "R13 kept as NULL + flag column")

    # ---- rooms
    add("rooms", "Total rows", len(r_raw), len(r), "Duplicates removed, bad rows rejected")
    add("rooms", "Distinct room-number spellings", spell(r_raw["RoomNumber"]),
        r["room_number"].nunique(), "R14 standardized to R101 format")
    add("rooms", "Distinct time-slot spellings", spell(r_raw["TimeSlot"]),
        r["time_slot"].nunique(), "R15 mapped to 3 standard blocks")
    add("rooms", "Repeated BookingID", r_raw.duplicated("BookingID").sum(),
        r.duplicated("booking_id").sum(), "R16 removed")
    add("rooms", "Missing StudentID (unhandled)", r_raw["StudentID"].isna().sum(),
        (r["student_id"].isna()).sum(), "R17 linked to UNKNOWN student (walk-in)")
    add("rooms", "DurationHours stored as text ('hrs')",
        r_raw["DurationHours"].astype(str).str.contains("hrs").sum(), 0,
        "R18 text removed, cast to decimal")
    add("rooms", "Distinct date formats", count_patterns(r_raw["BookingDate"]),
        count_patterns(r["booking_date"]), "R19 converted to ISO 8601")
    return pd.DataFrame(m)


# =====================================================================
# ORCHESTRATION
# =====================================================================
def transform_all(books_raw, digital_raw, rooms_raw, master_raw):
    """Pure function: raw DataFrames in -> clean DataFrames + log + metrics."""
    log = ErrorLog()
    master = {}
    for r in master_raw.to_dict("records"):
        sid = (clean_text(r["StudentID"]) or "").upper()
        dept_raw = clean_text(r["Department"])
        master[sid] = {"department": DEPT_MAP.get(dept_raw.lower()) if dept_raw else None,
                       "level": clean_text(r["Level"])}

    books = transform_books(books_raw, master, log)
    digital = transform_digital(digital_raw, log)
    rooms = transform_rooms(rooms_raw, master, log)
    metrics = build_metrics(books_raw, digital_raw, rooms_raw, books, digital, rooms)
    return books, digital, rooms, metrics, log


def read_staging(conn, table, columns):
    with conn.cursor() as cur:
        cur.execute(f"SELECT {', '.join('`'+c+'`' for c in columns)} "
                    f"FROM {table} ORDER BY stg_id")
        return pd.DataFrame(cur.fetchall(), columns=columns)


def save_error_log(conn, log):
    with conn.cursor() as cur:
        cur.execute("TRUNCATE TABLE etl_error_log")
        if log.items:
            cur.executemany(
                "INSERT INTO etl_error_log (source_name, source_row_id, rule_name, "
                "raw_value, action_taken) VALUES (%s, %s, %s, %s, %s)", log.items)
    conn.commit()
    path = os.path.join(cfg.BASE_DIR, "error_log_sample.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("source | row_id | rule | raw_value | action_taken\n")
        for item in log.items:
            f.write(" | ".join(item) + "\n")
    return path


def main():
    print("=== ETL STEP 2: TRANSFORM (staging -> clean data) ===\n")
    conn = pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
                           password=cfg.DB_PASSWORD, database=cfg.DB_NAME,
                           charset="utf8mb4")
    try:
        books_raw = read_staging(conn, "stg_book_transactions",
            ["TransactionID", "StudentID", "BookISBN", "CheckoutDate",
             "ReturnDate", "Department", "BookCategory"])
        digital_raw = read_staging(conn, "stg_digital_usage",
            ["source_sheet", "Date", "UserType", "ResourceType", "ResourceTitle",
             "Faculty", "DownloadCount", "Duration_Minutes"])
        rooms_raw = read_staging(conn, "stg_room_bookings",
            ["BookingID", "RoomNumber", "BookingDate", "TimeSlot", "StudentID",
             "DurationHours", "Purpose"])
        master_raw = read_staging(conn, "stg_student_master",
            ["StudentID", "Department", "Level"])
        if books_raw.empty or digital_raw.empty or rooms_raw.empty:
            print("Staging is empty. Run etl_01_extract.py first.")
            sys.exit(1)

        books, digital, rooms, metrics, log = transform_all(
            books_raw, digital_raw, rooms_raw, master_raw)

        os.makedirs(OUT_DIR, exist_ok=True)
        books.to_csv(os.path.join(OUT_DIR, "clean_book_loans.csv"), index=False)
        digital.to_csv(os.path.join(OUT_DIR, "clean_digital.csv"), index=False)
        rooms.to_csv(os.path.join(OUT_DIR, "clean_rooms.csv"), index=False)
        metrics.to_csv(os.path.join(OUT_DIR, "data_quality_metrics.csv"), index=False)
        log_path = save_error_log(conn, log)
    finally:
        conn.close()

    print("BEFORE vs AFTER (problems remaining)\n")
    print(metrics[["source", "metric", "before", "after"]].to_string(index=False))

    print("\nERROR / REPAIR LOG - entries per rule")
    for rule, n in sorted(Counter(item[2] for item in log.items).items()):
        print(f"  {rule:<34}{n:>5}")
    print(f"\nTotal log entries : {len(log.items)}")
    print(f"Clean rows        : books={len(books)}  digital={len(digital)}  rooms={len(rooms)}")
    print(f"Files written     : {OUT_DIR}")
    print(f"Error log file    : {log_path}")


if __name__ == "__main__":
    main()
