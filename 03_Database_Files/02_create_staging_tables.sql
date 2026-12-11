-- =====================================================================
-- 02_create_staging_tables.sql
-- Purpose : Create the STAGING area = the "waiting room" for raw data.
-- Rule    : Staging columns are ALL text (VARCHAR). We load the messy
--           data exactly as it arrives, WITHOUT fixing anything.
--           Cleaning happens later in the ETL step.
--           Why text? A date like "Jan 15, 2024" or a number like
--           "1,200" would be REJECTED by a DATE or INT column.
-- Column names mirror the source files so the mapping is easy to audit.
-- Safe to re-run (IF NOT EXISTS).
-- =====================================================================

USE library_dw;

-- ---------------------------------------------------------------
-- Source 1: book_transactions.csv
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg_book_transactions (
    stg_id          INT AUTO_INCREMENT PRIMARY KEY,   -- our own row number
    TransactionID   VARCHAR(20),
    StudentID       VARCHAR(30),
    BookISBN        VARCHAR(30),
    CheckoutDate    VARCHAR(30),
    ReturnDate      VARCHAR(30),                      -- NULL = not returned
    Department      VARCHAR(60),
    BookCategory    VARCHAR(60),
    loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP  -- audit: when loaded
);

-- ---------------------------------------------------------------
-- Source 2: digital_usage.xlsx (3 sheets combined into one table)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg_digital_usage (
    stg_id           INT AUTO_INCREMENT PRIMARY KEY,
    source_sheet     VARCHAR(40),     -- which sheet it came from; each sheet
                                      -- has its own date format, so we need it
    `Date`           VARCHAR(30),
    UserType         VARCHAR(30),
    ResourceType     VARCHAR(30),
    ResourceTitle    VARCHAR(60),
    Faculty          VARCHAR(60),
    DownloadCount    VARCHAR(20),     -- text because of values like "1,200"
    Duration_Minutes VARCHAR(20),
    loaded_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------
-- Source 3: room_bookings.csv
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg_room_bookings (
    stg_id          INT AUTO_INCREMENT PRIMARY KEY,
    BookingID       VARCHAR(20),
    RoomNumber      VARCHAR(20),
    BookingDate     VARCHAR(30),
    TimeSlot        VARCHAR(30),
    StudentID       VARCHAR(30),      -- NULL = walk-in
    DurationHours   VARCHAR(20),      -- text because of values like "3.0 hrs"
    Purpose         VARCHAR(50),
    loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------
-- Helper: student_master.csv (reference list of real students)
-- Used to fill missing departments and to know Undergraduate/Graduate.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS stg_student_master (
    stg_id          INT AUTO_INCREMENT PRIMARY KEY,
    StudentID       VARCHAR(30),
    Department      VARCHAR(60),
    Level           VARCHAR(30),
    loaded_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ---------------------------------------------------------------
-- ETL error log: every row the ETL rejects or repairs is recorded here.
-- (The PDF requires "log transformation errors for review".)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS etl_error_log (
    error_id        INT AUTO_INCREMENT PRIMARY KEY,
    source_name     VARCHAR(40),      -- books / digital / rooms
    source_row_id   VARCHAR(30),      -- e.g. the TransactionID
    rule_name       VARCHAR(60),      -- e.g. DATE_PARSE_FAILED
    raw_value       VARCHAR(100),     -- the bad value we saw
    action_taken    VARCHAR(100),     -- e.g. "set to Unknown"
    logged_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Proof it worked: lists all tables in the database
SHOW TABLES;
