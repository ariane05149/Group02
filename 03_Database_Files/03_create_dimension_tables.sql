-- =====================================================================
-- 03_create_dimension_tables.sql
-- Purpose : Create the DIMENSION tables (the "who / what / when / where")
--           and fill the small fixed ones (departments, rooms, slots...).
-- Conventions
--   * <name>_key  = SURROGATE KEY: a number WE invent as the primary key.
--   * Key -1      = the "Unknown / Not applicable" row. Facts point to it
--                   instead of storing NULL, so no data is ever lost.
--                   (We use -1, not 0, because MySQL/MariaDB treat 0 in an
--                   AUTO_INCREMENT column as "give me the next number".)
--   * dim_date and dim_student are filled later by the ETL script.
-- Safe to re-run: IF NOT EXISTS and INSERT IGNORE never duplicate rows.
-- =====================================================================

USE library_dw;

-- ---------------------------------------------------------------
-- dim_date : ONE calendar shared by all three services (conformed).
-- date_key uses the readable form YYYYMMDD (e.g. 20240315).
-- Filled by the ETL script, because a calendar is computed, not extracted.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_date (
    date_key       INT          NOT NULL PRIMARY KEY,
    full_date      DATE         NULL,
    day_of_month   TINYINT      NULL,
    day_name       VARCHAR(15)  NULL,
    day_of_week    TINYINT      NULL,      -- 1 = Monday ... 7 = Sunday
    week_of_year   TINYINT      NULL,
    month_num      TINYINT      NULL,
    month_name     VARCHAR(15)  NULL,
    quarter_num    TINYINT      NULL,
    calendar_year  SMALLINT     NULL,
    is_weekend     TINYINT(1)   NULL,
    UNIQUE KEY uq_dim_date_full_date (full_date)
);
-- Row used when a date does not exist (e.g. a book not returned yet)
INSERT IGNORE INTO dim_date (date_key, full_date, day_name, month_name)
VALUES (-1, NULL, 'Not applicable', 'Not applicable');

-- ---------------------------------------------------------------
-- dim_department : the 6 standard departments (conformed, shared)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_department (
    department_key   INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    department_name  VARCHAR(50) NOT NULL,
    UNIQUE KEY uq_department_name (department_name)
);
INSERT IGNORE INTO dim_department (department_key, department_name)
VALUES (-1, 'Unknown');
INSERT IGNORE INTO dim_department (department_name) VALUES
    ('Computer Science'), ('Engineering'), ('Business'),
    ('Medicine'), ('Education'), ('Law');

-- ---------------------------------------------------------------
-- dim_student : one row per student. We keep a MASKED copy of the ID
-- so dashboards can show it without exposing the real identifier.
-- Filled by the ETL script from student_master.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_student (
    student_key        INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    student_id         VARCHAR(30) NOT NULL,
    student_id_masked  VARCHAR(30) NOT NULL,
    student_level      VARCHAR(20) NOT NULL DEFAULT 'Unknown',
    UNIQUE KEY uq_student_id (student_id)
);
-- Walk-ins (room bookings with no StudentID) point to this row
INSERT IGNORE INTO dim_student (student_key, student_id, student_id_masked, student_level)
VALUES (-1, 'UNKNOWN', 'UNKNOWN', 'Unknown');

-- ---------------------------------------------------------------
-- dim_book : a book as recorded in the loan system.
-- NOTE: the source stores the category on each transaction, so one row
-- here = ISBN + category together.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_book (
    book_key       INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    book_isbn      VARCHAR(20) NOT NULL,
    book_category  VARCHAR(50) NOT NULL,
    UNIQUE KEY uq_book (book_isbn, book_category)
);

-- ---------------------------------------------------------------
-- dim_digital_resource : an e-book / journal / article by title
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_digital_resource (
    resource_key    INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    resource_title  VARCHAR(60) NOT NULL,
    resource_type   VARCHAR(20) NOT NULL,      -- E-book, Journal, Article
    UNIQUE KEY uq_resource (resource_title, resource_type)
);

-- ---------------------------------------------------------------
-- dim_user_type : who downloaded (standardized categories)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_user_type (
    user_type_key   INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_type_name  VARCHAR(30) NOT NULL,
    UNIQUE KEY uq_user_type_name (user_type_name)
);
INSERT IGNORE INTO dim_user_type (user_type_key, user_type_name)
VALUES (-1, 'Unknown');
INSERT IGNORE INTO dim_user_type (user_type_name) VALUES
    ('Student'), ('Graduate Student'), ('Staff'), ('Faculty');

-- ---------------------------------------------------------------
-- dim_room : the 7 study rooms, in the standard format R101
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_room (
    room_key      INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    room_number   VARCHAR(10) NOT NULL,
    floor_number  TINYINT     NULL,
    UNIQUE KEY uq_room_number (room_number)
);
INSERT IGNORE INTO dim_room (room_number, floor_number) VALUES
    ('R101', 1), ('R102', 1), ('R103', 1),
    ('R201', 2), ('R202', 2), ('R203', 2),
    ('R301', 3);

-- ---------------------------------------------------------------
-- dim_time_slot : standard time blocks for the messy slot labels
--   Morning, AM, 8AM-10AM      -> Morning   (08:00-12:00)
--   Afternoon, PM, 1PM-3PM     -> Afternoon (12:00-17:00)
--   Evening, Eve, 5PM-7PM      -> Evening   (17:00-21:00)
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_time_slot (
    time_slot_key  INT         NOT NULL AUTO_INCREMENT PRIMARY KEY,
    slot_name      VARCHAR(20) NOT NULL,
    start_time     TIME        NULL,
    end_time       TIME        NULL,
    UNIQUE KEY uq_slot_name (slot_name)
);
INSERT IGNORE INTO dim_time_slot (time_slot_key, slot_name, start_time, end_time)
VALUES (-1, 'Unknown', NULL, NULL);
INSERT IGNORE INTO dim_time_slot (slot_name, start_time, end_time) VALUES
    ('Morning',   '08:00:00', '12:00:00'),
    ('Afternoon', '12:00:00', '17:00:00'),
    ('Evening',   '17:00:00', '21:00:00');

-- ---------------------------------------------------------------
-- Proof it worked: row counts of the pre-filled tables
-- Expected: dim_department 7, dim_room 7, dim_time_slot 4,
--           dim_user_type 5, dim_student 1, dim_date 1
-- ---------------------------------------------------------------
SHOW TABLES;
SELECT 'dim_department' AS table_name, COUNT(*) AS row_count FROM dim_department
UNION ALL SELECT 'dim_room',       COUNT(*) FROM dim_room
UNION ALL SELECT 'dim_time_slot',  COUNT(*) FROM dim_time_slot
UNION ALL SELECT 'dim_user_type',  COUNT(*) FROM dim_user_type
UNION ALL SELECT 'dim_student',    COUNT(*) FROM dim_student
UNION ALL SELECT 'dim_date',       COUNT(*) FROM dim_date;
