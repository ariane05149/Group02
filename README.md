# Group 2 | University Library Analytics Data Warehouse

Data Mining and Data Warehousing | FA1 Group Work | December 2026

**Team:** ABIZERA Ariane Fanny (Data Architect), MANZI Kivura Calvan (ETL and Data Quality), ELysee Tuyisenge (Analytics and Security)

A data warehouse that combines three library systems (book lending, digital downloads, study room bookings) into one database, cleans the data with a Python ETL pipeline, and answers the Library Committee's questions with SQL queries and Excel dashboards.

## Folder structure

```
Group02_LibraryDW/
|-- 01_Design_Document.pdf            architecture, ERD, ETL flowchart, data dictionary, justifications
|-- 02_Final_Presentation.pptx        slides with speaker notes
|-- 03_Database_Files/                SQL scripts 01-05, sample_data.sql, README.md
|-- 04_ETL_Files/                     ETL scripts, quality report, rules, error log
|-- 05_Analytics_Package/             19 SQL queries, results, OLAP demo
|-- 06_Dashboards/                    executive, department, operational dashboards + guide
|-- 07_Security_Documentation/        RBAC policy, security implementation, backup plan, scripts
|-- 08_User_Guide.pdf                 for non-technical staff
|-- 09_Source_Data/                   original CSV and Excel files
`-- 10_Team_Contribution_Report.pdf
```

## How to run everything (XAMPP + Python)

1. Start MySQL in XAMPP. Install Python packages: `pip install pandas pymysql openpyxl`
2. Create the database: run the five scripts in `03_Database_Files` in order (see its README).
3. Run the ETL from `04_ETL_Files`:
   `python etl_01_extract.py`, then `etl_02_transform.py`, `etl_03_load_dimensions.py`, `etl_04_load_facts.py`
4. Run the analytics from `05_Analytics_Package`: `python run_queries.py` (creates the view `v_daily_usage` and `query_results.xlsx`)
5. Build the dashboards from `06_Dashboards`: `python build_dashboards.py`
6. Security: run `07_Security_Documentation/security_setup.sql` as root, then `python test_security.py` (expected: **13 of 13 tests passed**)
7. Backup test: `python backup_and_restore_test.py`

## Key numbers

| Item | Value |
|---|---|
| Book loans | 3,000 (after removing 70 duplicate/invalid rows) |
| Digital downloads | 373,226 (2,500 records) |
| Room bookings | 2,000 (after removing 60 duplicates/invalid rows) |
| Fact tables / dimensions | 3 / 8 (galaxy schema) |
| Cleaning rules | 20 (R01-R20) |
| Business queries | 19 |

## Security note

The passwords in `security_setup.sql` and `test_security.py` are **demo values** for a local XAMPP test. Never reuse them on a real server.
