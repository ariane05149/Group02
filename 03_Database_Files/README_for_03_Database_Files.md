# Database Setup Instructions (03_Database_Files)

Project: **University Library Analytics Data Warehouse** | Group 2
Database: `library_dw` (MariaDB 10.4 in XAMPP; also works with MySQL 8)

## What is in this folder

| File | Purpose |
|---|---|
| `01_create_database.sql` | Creates the database `library_dw` (utf8mb4) |
| `02_create_staging_tables.sql` | 4 staging tables (`stg_*`) + `etl_error_log` |
| `03_create_dimension_tables.sql` | 8 dimension tables and their fixed rows (departments, rooms, time slots, user types, Unknown members) |
| `04_create_fact_tables.sql` | 3 fact tables with 14 foreign keys (galaxy schema) |
| `05_create_indexes.sql` | 7 extra indexes for the business queries |
| `sample_data.sql` | A handful of example rows for quick testing (optional) |
| `database_setup_log.docx` | Screenshot-style log of our own setup session in the MariaDB console |

## Requirements

- XAMPP for Windows with **MySQL (MariaDB) running** (start it in the XAMPP Control Panel)
- Python 3.10+ with `pandas`, `pymysql`, `openpyxl` (needed later for the ETL):
  `pip install pandas pymysql openpyxl`

## Step by step

1. Copy the project folder to a short path, for example `C:/Group02_LibraryDW`.
2. Open the XAMPP shell and start the console (default user `root`, empty password):
   ```
   mysql -u root
   ```
3. Run the scripts **in this order** (order matters: facts point to dimensions):
   ```
   source C:/Group02_LibraryDW/03_Database_Files/01_create_database.sql;
   source C:/Group02_LibraryDW/03_Database_Files/02_create_staging_tables.sql;
   source C:/Group02_LibraryDW/03_Database_Files/03_create_dimension_tables.sql;
   source C:/Group02_LibraryDW/03_Database_Files/04_create_fact_tables.sql;
   source C:/Group02_LibraryDW/03_Database_Files/05_create_indexes.sql;
   ```
   Use forward slashes in the path, even on Windows.
4. Check the result. Every script ends with a "proof it worked" query:
   - After 04: `SHOW TABLES;` should list **16 tables** (5 staging/log + 8 dimensions + 3 facts)
   - After 04: the foreign key query should return **14 rows**
   - After 05: **7 indexes**
5. Load the data with the ETL (see `04_ETL_Files`): run `etl_01_extract.py`, `etl_02_transform.py`, `etl_03_load_dimensions.py`, `etl_04_load_facts.py` in that order.
   Expected row counts: loans **3,000**, downloads **2,500**, room bookings **2,000**.

All scripts are safe to run again: they use `IF NOT EXISTS` and `INSERT IGNORE`, so nothing is duplicated or deleted.

## About sample_data.sql

It adds about ten example rows so the tables can be tested without running the ETL.
**Run it only on an empty or test copy of the database.** If you run it after the full ETL it adds its example rows to the real totals.

## Common problems

| Problem | Fix |
|---|---|
| `ERROR 1146 table doesn't exist` | A script was skipped; run them in the order above |
| `Can't connect to MySQL server` | Start MySQL in the XAMPP Control Panel |
| Month names fail to parse in the ETL | The computer's language must be English (the ETL uses English month names) |
| `Access denied for user root` | If you set a root password, put it in `04_ETL_Files/etl_config.py` |
