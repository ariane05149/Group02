"""
generate_messy_data.py
Creates the 3 messy source files for the University Library Analytics project.
Run:  python generate_messy_data.py
Output folder: 09_Source_Data/
The random seed is fixed so every teammate gets IDENTICAL data.
"""
import os
import random
from datetime import date, timedelta

import pandas as pd

random.seed(42)
OUT = "09_Source_Data"
os.makedirs(OUT, exist_ok=True)

# ---------------------------------------------------------------
# Reference data (the "truth" we will later standardize to)
# ---------------------------------------------------------------
DEPT_VARIANTS = {
    "Computer Science": ["CS", "Computer Science", "CompSci", "comp sci"],
    "Engineering":      ["ENG", "Engineering", "Engr", "engineering"],
    "Business":         ["BUS", "Business", "Biz Admin", "Business Admin"],
    "Medicine":         ["MED", "Medicine", "Med", "Medical Sciences"],
    "Education":        ["EDU", "Education", "Educ"],
    "Law":              ["LAW", "Law", "Legal Studies"],
}
DEPTS = list(DEPT_VARIANTS)
START, END = date(2023, 1, 1), date(2024, 12, 31)


def rand_date():
    return START + timedelta(days=random.randint(0, (END - START).days))


# Student master (used later for "lookup missing department" rule)
students = []
for i in range(1, 301):
    students.append({
        "StudentID": f"STU-{random.choice([2021, 2022, 2023, 2024])}-{i:03d}",
        "Department": random.choice(DEPTS),
        "Level": random.choice(["Undergraduate", "Undergraduate", "Graduate"]),
    })
master = pd.DataFrame(students)
master.to_csv(f"{OUT}/student_master.csv", index=False)

# ---------------------------------------------------------------
# SOURCE 1: book_transactions.csv
# ---------------------------------------------------------------
CATS = ["Fiction", "Reference", "Textbook", "Journal Bound", "Biography"]
ISBNS = [f"978-{random.randint(1000000000, 9999999999)}" for _ in range(60)]


def messy_book_date(d):
    """Old records use different formats."""
    r = random.random()
    if r < 0.70:
        return d.strftime("%Y-%m-%d")
    if r < 0.85:
        return d.strftime("%d/%m/%Y")
    return d.strftime("%b %d, %Y")


rows = []
for tid in range(1001, 4001):
    s = master.sample(1, random_state=random.randint(0, 10**6)).iloc[0]
    out = rand_date()
    ret = out + timedelta(days=random.randint(1, 45))
    ret_val = None if random.random() < 0.15 else messy_book_date(ret)
    dept = random.choice(DEPT_VARIANTS[s.Department])
    if random.random() < 0.03:           # 3% missing department
        dept = None
    rows.append({
        "TransactionID": tid,
        "StudentID": s.StudentID,
        "BookISBN": random.choice(ISBNS),
        "CheckoutDate": messy_book_date(out),
        "ReturnDate": ret_val,
        "Department": dept,
        "BookCategory": random.choice(CATS),
    })
books = pd.DataFrame(rows)
# exact duplicates (same TransactionID twice)
books = pd.concat([books, books.sample(40, random_state=1)], ignore_index=True)
# logical duplicates (same student, book, date, NEW transaction id)
logical = books.sample(30, random_state=2).copy()
logical["TransactionID"] = range(9001, 9031)
books = pd.concat([books, logical], ignore_index=True).sample(frac=1, random_state=3)
books.to_csv(f"{OUT}/book_transactions.csv", index=False)

# ---------------------------------------------------------------
# SOURCE 2: digital_usage.xlsx  (3 sheets, 3 date formats)
# ---------------------------------------------------------------
USER_TYPES = ["Student", "Student", "Grad Student", "Staff", "Faculty",
              "student", "GRAD STUDENT"]
RES_TYPES = ["E-book", "e-Book", "E-BOOK", "Journal", "journal", "Article"]
TITLES = [f"Resource-{n:03d}" for n in range(1, 41)]


def digital_rows(n, fmt):
    data = []
    for _ in range(n):
        d = rand_date()
        if fmt == "us":
            ds = d.strftime("%m/%d/%Y")
        elif fmt == "ymd_swapped":            # YYYY-DD-MM  (the nasty one)
            ds = f"{d.year}-{d.day:02d}-{d.month:02d}"
        else:
            ds = d.strftime("%b %d, %Y")
        cnt = random.choice([1, 2, 3, 5, 8, 12, 23, 40, 150, 1200])
        cnt = f"{cnt:,}" if (cnt >= 1000 and random.random() < 0.8) else cnt
        dur = None if random.random() < 0.25 else random.choice([10, 20, 45, 60, 90, 120])
        dept = random.choice(DEPTS)
        data.append({
            "Date": ds,
            "UserType": random.choice(USER_TYPES),
            "ResourceType": random.choice(RES_TYPES),
            "ResourceTitle": random.choice(TITLES),
            "Faculty": random.choice(DEPT_VARIANTS[dept]),
            "DownloadCount": cnt,
            "Duration_Minutes": dur,
        })
    return pd.DataFrame(data)


sheets = {
    "Sheet_2023_US": digital_rows(900, "us"),
    "Sheet_2024_ISO": digital_rows(900, "ymd_swapped"),
    "Sheet_Legacy": digital_rows(700, "text"),
}
with pd.ExcelWriter(f"{OUT}/digital_usage.xlsx") as xw:
    for name, df in sheets.items():
        df.to_excel(xw, sheet_name=name, index=False)

# ---------------------------------------------------------------
# SOURCE 3: room_bookings.csv
# ---------------------------------------------------------------
ROOMS = [101, 102, 103, 201, 202, 203, 301]
ROOM_FMT = ["R{n}", "R-{n}", "Room{n}", "r{n}"]
SLOTS = ["Morning", "8AM-10AM", "AM", "Afternoon", "1PM-3PM", "PM",
         "Evening", "5PM-7PM", "Eve"]
PURPOSES = ["Study", "Group Project", "Meeting"]


def messy_room_date(d):
    return d.strftime("%Y-%m-%d") if random.random() < 0.6 else d.strftime("%d-%b-%Y")


rooms = []
for bid in range(5001, 7001):
    d = rand_date()
    sid = None if random.random() < 0.08 else master.sample(1).iloc[0].StudentID
    dur = random.choice([1.0, 1.5, 2.0, 2.5, 3.0, 3.5])
    rooms.append({
        "BookingID": bid,
        "RoomNumber": random.choice(ROOM_FMT).format(n=random.choice(ROOMS)),
        "BookingDate": messy_room_date(d),
        "TimeSlot": random.choice(SLOTS),
        "StudentID": sid,
        "DurationHours": str(dur) if random.random() < 0.9 else f"{dur} hrs",
        "Purpose": random.choice(PURPOSES),
    })
rb = pd.DataFrame(rooms)
rb = pd.concat([rb, rb.sample(60, random_state=5)], ignore_index=True)  # system-error duplicates
rb = rb.sample(frac=1, random_state=6)
rb.to_csv(f"{OUT}/room_bookings.csv", index=False)

print("Done! Files created in", OUT)
print(f"  book_transactions.csv : {len(books)} rows")
print(f"  digital_usage.xlsx    : {sum(len(d) for d in sheets.values())} rows (3 sheets)")
print(f"  room_bookings.csv     : {len(rb)} rows")
print(f"  student_master.csv    : {len(master)} rows (helper file)")
