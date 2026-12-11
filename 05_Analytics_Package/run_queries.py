"""
run_queries.py
Runs EVERY query in business_queries.sql against the warehouse and saves
all the answers in ONE Excel file: query_results.xlsx
(one sheet per query + an "Index" sheet listing what each sheet answers).

Put this file in the SAME folder as business_queries.sql
(05_Analytics_Package). The folder 04_ETL_Files must sit next to it.

Run:   python run_queries.py
"""
import os
import re
import sys
from decimal import Decimal

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
ETL_DIR = os.path.join(os.path.dirname(HERE), "04_ETL_Files")
sys.path.insert(0, ETL_DIR)
try:
    import etl_config as cfg
except ImportError:
    print("Cannot find etl_config.py.")
    print("Expected it here:", ETL_DIR)
    print("Folders 04_ETL_Files and 05_Analytics_Package must be side by side.")
    sys.exit(1)
import pymysql

SQL_FILE = os.path.join(HERE, "business_queries.sql")
OUT_FILE = os.path.join(HERE, "query_results.xlsx")
LABEL = re.compile(r"^--\s+(Q\d+[a-z]?)\s+(.*)$")


def read_queries(path):
    """Split the .sql file into (label, title, sql) items.
    The label (Q1, Q6a...) and title come from the comment above each query."""
    items, buf, label, title = [], [], None, ""
    with open(path, encoding="utf-8") as f:
        for line in f:
            text = line.strip()
            if text.startswith("--"):
                m = LABEL.match(text)
                if m:
                    label, title = m.group(1), m.group(2).strip()
                continue
            if not text and not buf:
                continue
            buf.append(line.rstrip("\n"))
            if text.endswith(";"):
                sql = "\n".join(buf).strip().rstrip(";")
                items.append((label, title, sql))
                buf, label, title = [], None, ""
    return items


def tidy(df):
    """MariaDB returns SUM() as Decimal; turn it into plain numbers for Excel."""
    def fix(v):
        if isinstance(v, Decimal):
            return int(v) if v == v.to_integral_value() else float(v)
        return v
    for col in df.columns:
        df[col] = df[col].map(fix)
    return df


def format_sheet(ws):
    from openpyxl.styles import Font
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A2"
    for col in ws.columns:
        width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(width + 3, 45)


def main():
    print("=== Running business queries ===\n")
    if not os.path.exists(SQL_FILE):
        print("business_queries.sql not found next to this script:", SQL_FILE)
        sys.exit(1)
    try:
        conn = pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
                               password=cfg.DB_PASSWORD, database=cfg.DB_NAME,
                               charset="utf8mb4")
    except Exception as err:
        print("Cannot connect to the database:", err)
        print("Is MySQL green in the XAMPP Control Panel?")
        sys.exit(1)

    results, index_rows, counter = [], [], 0
    with conn.cursor() as cur:
        for label, title, sql in read_queries(SQL_FILE):
            if sql.upper().startswith("USE "):
                continue
            if sql.upper().startswith("CREATE OR REPLACE VIEW"):
                cur.execute(sql)
                print("OK    view v_daily_usage created (the OLAP cube)")
                continue
            counter += 1
            label = label or f"Query{counter}"
            try:
                cur.execute(sql)
                columns = [d[0] for d in cur.description]
                df = tidy(pd.DataFrame(cur.fetchall(), columns=columns))
                results.append((label, df))
                index_rows.append({"sheet": label, "what it answers": title,
                                   "rows": len(df), "status": "OK"})
                print(f"OK    {label:<5} {len(df):>4} rows   {title[:60]}")
            except Exception as err:
                index_rows.append({"sheet": label, "what it answers": title,
                                   "rows": 0, "status": f"ERROR: {err}"[:200]})
                print(f"ERROR {label:<5} {err}")
    conn.close()

    try:
        with pd.ExcelWriter(OUT_FILE, engine="openpyxl") as xw:
            pd.DataFrame(index_rows).to_excel(xw, sheet_name="Index", index=False)
            format_sheet(xw.sheets["Index"])
            for label, df in results:
                df.to_excel(xw, sheet_name=label[:31], index=False)
                format_sheet(xw.sheets[label[:31]])
    except PermissionError:
        print("\nCannot write the Excel file. Close query_results.xlsx if it is open, then run again.")
        sys.exit(1)

    failed = [r for r in index_rows if r["status"] != "OK"]
    print(f"\nDone: {len(results)} queries saved, {len(failed)} failed.")
    print("Open this file in Excel:", OUT_FILE)


if __name__ == "__main__":
    main()
