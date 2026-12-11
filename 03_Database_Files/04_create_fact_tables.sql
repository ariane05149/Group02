-- =====================================================================
-- 04_create_fact_tables.sql
-- Purpose : Create the three FACT tables = the events + the numbers.
--           Together with the shared dimensions they form a GALAXY
--           schema (fact constellation): three stars sharing dim_date,
--           dim_department and dim_student.
-- Must run AFTER 03_create_dimension_tables.sql (facts point to dims).
-- Each FOREIGN KEY guarantees a fact can only point to a dimension row
-- that really exists (referential integrity).
-- Safe to re-run (IF NOT EXISTS).
-- =====================================================================

USE library_dw;

-- ---------------------------------------------------------------
-- FACT 1: fact_book_loan
-- GRAIN : one row = one book checkout by one student.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_book_loan (
    book_loan_key      INT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    transaction_id     INT        NOT NULL,   -- source ID (degenerate dimension)
    checkout_date_key  INT        NOT NULL,   -- -> dim_date
    return_date_key    INT        NOT NULL,   -- -> dim_date (-1 = not returned)
    student_key        INT        NOT NULL,   -- -> dim_student
    book_key           INT        NOT NULL,   -- -> dim_book
    department_key     INT        NOT NULL,   -- -> dim_department
    -- measures
    loan_count         TINYINT    NOT NULL DEFAULT 1,   -- always 1, so we can SUM it
    loan_days          INT        NULL,                 -- NULL while not returned
    is_returned        TINYINT(1) NOT NULL DEFAULT 0,   -- 1 = returned, 0 = still out
    etl_loaded_at      TIMESTAMP  NOT NULL DEFAULT CURRENT_TIMESTAMP,

    UNIQUE KEY uq_loan_transaction (transaction_id),
    -- business rule: same student + same book + same day = ONE loan
    UNIQUE KEY uq_loan_business (student_key, book_key, checkout_date_key),

    CONSTRAINT fk_loan_checkout   FOREIGN KEY (checkout_date_key) REFERENCES dim_date (date_key),
    CONSTRAINT fk_loan_return     FOREIGN KEY (return_date_key)   REFERENCES dim_date (date_key),
    CONSTRAINT fk_loan_student    FOREIGN KEY (student_key)       REFERENCES dim_student (student_key),
    CONSTRAINT fk_loan_book       FOREIGN KEY (book_key)          REFERENCES dim_book (book_key),
    CONSTRAINT fk_loan_department FOREIGN KEY (department_key)    REFERENCES dim_department (department_key)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- FACT 2: fact_digital_download
-- GRAIN : one row = one cleaned record of the digital usage log
--         (one date, user type, resource and department).
-- The source has no StudentID, so there is no student_key here.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_digital_download (
    download_key         INT        NOT NULL AUTO_INCREMENT PRIMARY KEY,
    date_key             INT        NOT NULL,   -- -> dim_date
    resource_key         INT        NOT NULL,   -- -> dim_digital_resource
    user_type_key        INT        NOT NULL,   -- -> dim_user_type
    department_key       INT        NOT NULL,   -- -> dim_department
    -- measures
    download_count       INT        NOT NULL,
    duration_minutes     INT        NULL,                 -- NULL = legacy, not recorded
    is_duration_missing  TINYINT(1) NOT NULL DEFAULT 0,   -- flag for the 25% missing
    etl_loaded_at        TIMESTAMP  NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_dl_date       FOREIGN KEY (date_key)       REFERENCES dim_date (date_key),
    CONSTRAINT fk_dl_resource   FOREIGN KEY (resource_key)   REFERENCES dim_digital_resource (resource_key),
    CONSTRAINT fk_dl_user_type  FOREIGN KEY (user_type_key)  REFERENCES dim_user_type (user_type_key),
    CONSTRAINT fk_dl_department FOREIGN KEY (department_key) REFERENCES dim_department (department_key)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- FACT 3: fact_room_booking
-- GRAIN : one row = one study room reservation.
-- department_key comes from looking the student up in student master
-- (the room source has no department). Walk-ins -> Unknown (-1).
-- purpose (Study / Group Project / Meeting) is kept as a simple column:
-- a deliberate simplification instead of a 9th dimension.
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_room_booking (
    room_booking_key  INT          NOT NULL AUTO_INCREMENT PRIMARY KEY,
    booking_id        INT          NOT NULL,   -- source ID (degenerate dimension)
    date_key          INT          NOT NULL,   -- -> dim_date
    student_key       INT          NOT NULL,   -- -> dim_student (-1 = walk-in)
    room_key          INT          NOT NULL,   -- -> dim_room
    time_slot_key     INT          NOT NULL,   -- -> dim_time_slot
    department_key    INT          NOT NULL,   -- -> dim_department
    purpose           VARCHAR(30)  NULL,
    -- measures
    booking_count     TINYINT      NOT NULL DEFAULT 1,
    duration_hours    DECIMAL(4,1) NOT NULL,
    etl_loaded_at     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,

    UNIQUE KEY uq_booking_id (booking_id),

    CONSTRAINT fk_rb_date       FOREIGN KEY (date_key)       REFERENCES dim_date (date_key),
    CONSTRAINT fk_rb_student    FOREIGN KEY (student_key)    REFERENCES dim_student (student_key),
    CONSTRAINT fk_rb_room       FOREIGN KEY (room_key)       REFERENCES dim_room (room_key),
    CONSTRAINT fk_rb_time_slot  FOREIGN KEY (time_slot_key)  REFERENCES dim_time_slot (time_slot_key),
    CONSTRAINT fk_rb_department FOREIGN KEY (department_key) REFERENCES dim_department (department_key)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------
-- Proof it worked.
-- 1) All tables (expected: 16 = 5 staging/log + 8 dimensions + 3 facts)
-- 2) Every relationship the database knows about (expected: 14 rows)
-- ---------------------------------------------------------------
SHOW TABLES;

SELECT TABLE_NAME        AS fact_table,
       COLUMN_NAME       AS foreign_key_column,
       REFERENCED_TABLE_NAME AS points_to
FROM information_schema.KEY_COLUMN_USAGE
WHERE TABLE_SCHEMA = 'library_dw'
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME, COLUMN_NAME;
