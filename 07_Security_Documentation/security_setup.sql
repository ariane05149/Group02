-- NOTE: the passwords in this file are DEMO values for a local XAMPP test.
-- Never reuse them on a real server; set strong passwords and keep them out of GitHub.
-- =====================================================================
-- security_setup.sql
-- Role-Based Access Control (RBAC) + data masking for library_dw.
-- Run as root (the XAMPP shell:  mysql -u root).
-- Safe to re-run.
--
-- DESIGN
--   ROLES (what a person is allowed to do)
--     library_admin      full access to everything in library_dw
--     library_analyst    read-only; sees ALL data but NEVER real student IDs
--     library_dept_head  read-only; sees ONLY the rows of their own department
--   USERS (real accounts) get a role. Privileges belong to roles, so adding
--   a new analyst later = one GRANT line, no re-doing permissions.
--
--   MASKING     real StudentID is hidden. Secure views show the masked copy
--               (STU-****-201). Column-level GRANT blocks dim_student.student_id.
--   ROW-LEVEL   MariaDB has no built-in row-level security, so department
--   SECURITY    heads query special views (dh_*) that filter on the
--               logged-in user's name using the table sec_user_department.
-- =====================================================================

USE library_dw;

-- ---------------------------------------------------------------
-- 1. Which database user belongs to which department
-- ---------------------------------------------------------------
CREATE TABLE IF NOT EXISTS sec_user_department (
    db_user         VARCHAR(50) NOT NULL,
    department_key  INT         NOT NULL,
    PRIMARY KEY (db_user, department_key),
    CONSTRAINT fk_secud_department FOREIGN KEY (department_key)
        REFERENCES dim_department (department_key)
) ENGINE=InnoDB;

INSERT IGNORE INTO sec_user_department (db_user, department_key)
SELECT 'head_engineering', department_key FROM dim_department
WHERE department_name = 'Engineering';

INSERT IGNORE INTO sec_user_department (db_user, department_key)
SELECT 'head_business', department_key FROM dim_department
WHERE department_name = 'Business';

-- ---------------------------------------------------------------
-- 2. SECURE VIEWS for analysts: all rows, MASKED student IDs
--    (readable column names, no surrogate keys, no real StudentID)
-- ---------------------------------------------------------------
CREATE OR REPLACE VIEW sv_book_loans AS
SELECT f.transaction_id,
       dc.full_date          AS checkout_date,
       dr.full_date          AS return_date,
       st.student_id_masked  AS student,
       st.student_level,
       dep.department_name,
       b.book_isbn, b.book_category,
       f.loan_days, f.is_returned
FROM fact_book_loan f
JOIN dim_date dc        ON dc.date_key = f.checkout_date_key
JOIN dim_date dr        ON dr.date_key = f.return_date_key
JOIN dim_student st     ON st.student_key = f.student_key
JOIN dim_department dep ON dep.department_key = f.department_key
JOIN dim_book b         ON b.book_key = f.book_key;

CREATE OR REPLACE VIEW sv_digital_downloads AS
SELECT d.full_date AS download_date,
       ut.user_type_name,
       r.resource_title, r.resource_type,
       dep.department_name,
       f.download_count, f.duration_minutes
FROM fact_digital_download f
JOIN dim_date d             ON d.date_key = f.date_key
JOIN dim_user_type ut       ON ut.user_type_key = f.user_type_key
JOIN dim_digital_resource r ON r.resource_key = f.resource_key
JOIN dim_department dep     ON dep.department_key = f.department_key;

CREATE OR REPLACE VIEW sv_room_bookings AS
SELECT f.booking_id,
       d.full_date           AS booking_date,
       rm.room_number,
       ts.slot_name,
       st.student_id_masked  AS student,
       st.student_level,
       dep.department_name,
       f.purpose, f.duration_hours
FROM fact_room_booking f
JOIN dim_date d         ON d.date_key = f.date_key
JOIN dim_room rm        ON rm.room_key = f.room_key
JOIN dim_time_slot ts   ON ts.time_slot_key = f.time_slot_key
JOIN dim_student st     ON st.student_key = f.student_key
JOIN dim_department dep ON dep.department_key = f.department_key;

-- ---------------------------------------------------------------
-- 3. DEPARTMENT-HEAD VIEWS: same columns, but ONLY the rows whose
--    department is linked to the logged-in user in sec_user_department.
--    USER() = the account that connected, e.g. 'head_business@localhost'.
-- ---------------------------------------------------------------
CREATE OR REPLACE VIEW dh_book_loans AS
SELECT f.transaction_id,
       dc.full_date          AS checkout_date,
       dr.full_date          AS return_date,
       st.student_id_masked  AS student,
       st.student_level,
       dep.department_name,
       b.book_isbn, b.book_category,
       f.loan_days, f.is_returned
FROM fact_book_loan f
JOIN dim_date dc        ON dc.date_key = f.checkout_date_key
JOIN dim_date dr        ON dr.date_key = f.return_date_key
JOIN dim_student st     ON st.student_key = f.student_key
JOIN dim_department dep ON dep.department_key = f.department_key
JOIN dim_book b         ON b.book_key = f.book_key
WHERE f.department_key IN (SELECT department_key FROM sec_user_department
                           WHERE db_user = SUBSTRING_INDEX(USER(), '@', 1));

CREATE OR REPLACE VIEW dh_digital_downloads AS
SELECT d.full_date AS download_date,
       ut.user_type_name,
       r.resource_title, r.resource_type,
       dep.department_name,
       f.download_count, f.duration_minutes
FROM fact_digital_download f
JOIN dim_date d             ON d.date_key = f.date_key
JOIN dim_user_type ut       ON ut.user_type_key = f.user_type_key
JOIN dim_digital_resource r ON r.resource_key = f.resource_key
JOIN dim_department dep     ON dep.department_key = f.department_key
WHERE f.department_key IN (SELECT department_key FROM sec_user_department
                           WHERE db_user = SUBSTRING_INDEX(USER(), '@', 1));

CREATE OR REPLACE VIEW dh_room_bookings AS
SELECT f.booking_id,
       d.full_date           AS booking_date,
       rm.room_number,
       ts.slot_name,
       st.student_id_masked  AS student,
       st.student_level,
       dep.department_name,
       f.purpose, f.duration_hours
FROM fact_room_booking f
JOIN dim_date d         ON d.date_key = f.date_key
JOIN dim_room rm        ON rm.room_key = f.room_key
JOIN dim_time_slot ts   ON ts.time_slot_key = f.time_slot_key
JOIN dim_student st     ON st.student_key = f.student_key
JOIN dim_department dep ON dep.department_key = f.department_key
WHERE f.department_key IN (SELECT department_key FROM sec_user_department
                           WHERE db_user = SUBSTRING_INDEX(USER(), '@', 1));

-- ---------------------------------------------------------------
-- 4. ROLES and their privileges
-- ---------------------------------------------------------------
CREATE ROLE IF NOT EXISTS library_admin;
CREATE ROLE IF NOT EXISTS library_analyst;
CREATE ROLE IF NOT EXISTS library_dept_head;

-- ADMIN: everything in the warehouse database
GRANT ALL PRIVILEGES ON library_dw.* TO library_admin;

-- ANALYST: read-only on facts, dimensions and views
GRANT SELECT ON library_dw.fact_book_loan         TO library_analyst;
GRANT SELECT ON library_dw.fact_digital_download  TO library_analyst;
GRANT SELECT ON library_dw.fact_room_booking      TO library_analyst;
GRANT SELECT ON library_dw.dim_date               TO library_analyst;
GRANT SELECT ON library_dw.dim_department         TO library_analyst;
GRANT SELECT ON library_dw.dim_book               TO library_analyst;
GRANT SELECT ON library_dw.dim_digital_resource   TO library_analyst;
GRANT SELECT ON library_dw.dim_user_type          TO library_analyst;
GRANT SELECT ON library_dw.dim_room               TO library_analyst;
GRANT SELECT ON library_dw.dim_time_slot          TO library_analyst;
-- COLUMN-LEVEL grant: the analyst may read every dim_student column EXCEPT student_id
GRANT SELECT (student_key, student_id_masked, student_level)
      ON library_dw.dim_student TO library_analyst;
GRANT SELECT ON library_dw.sv_book_loans          TO library_analyst;
GRANT SELECT ON library_dw.sv_digital_downloads   TO library_analyst;
GRANT SELECT ON library_dw.sv_room_bookings       TO library_analyst;
GRANT SELECT ON library_dw.v_daily_usage          TO library_analyst;
-- NOT granted: staging tables (raw student IDs), etl_error_log, sec_* tables

-- DEPARTMENT HEAD: only the three filtered views, nothing else
GRANT SELECT ON library_dw.dh_book_loans          TO library_dept_head;
GRANT SELECT ON library_dw.dh_digital_downloads   TO library_dept_head;
GRANT SELECT ON library_dw.dh_room_bookings       TO library_dept_head;

-- ---------------------------------------------------------------
-- 5. USERS (demo passwords: in production use long random passwords
--    stored in a password manager and rotate them)
-- Each account is created for THREE host names. A program on the same
-- computer can reach MariaDB as localhost, 127.0.0.1 or ::1 depending on
-- how it connects, and MariaDB treats them as different accounts. (This is
-- also why XAMPP's own root account exists three times.)
-- ---------------------------------------------------------------
CREATE USER IF NOT EXISTS 'lib_admin'@'localhost' IDENTIFIED BY 'LibAdmin2026x';
CREATE USER IF NOT EXISTS 'lib_admin'@'127.0.0.1' IDENTIFIED BY 'LibAdmin2026x';
CREATE USER IF NOT EXISTS 'lib_admin'@'::1' IDENTIFIED BY 'LibAdmin2026x';

CREATE USER IF NOT EXISTS 'lib_analyst'@'localhost' IDENTIFIED BY 'LibAnalyst2026x';
CREATE USER IF NOT EXISTS 'lib_analyst'@'127.0.0.1' IDENTIFIED BY 'LibAnalyst2026x';
CREATE USER IF NOT EXISTS 'lib_analyst'@'::1' IDENTIFIED BY 'LibAnalyst2026x';

CREATE USER IF NOT EXISTS 'head_engineering'@'localhost' IDENTIFIED BY 'HeadEng2026x';
CREATE USER IF NOT EXISTS 'head_engineering'@'127.0.0.1' IDENTIFIED BY 'HeadEng2026x';
CREATE USER IF NOT EXISTS 'head_engineering'@'::1' IDENTIFIED BY 'HeadEng2026x';

CREATE USER IF NOT EXISTS 'head_business'@'localhost' IDENTIFIED BY 'HeadBus2026x';
CREATE USER IF NOT EXISTS 'head_business'@'127.0.0.1' IDENTIFIED BY 'HeadBus2026x';
CREATE USER IF NOT EXISTS 'head_business'@'::1' IDENTIFIED BY 'HeadBus2026x';

GRANT library_admin TO 'lib_admin'@'localhost';
GRANT library_admin TO 'lib_admin'@'127.0.0.1';
GRANT library_admin TO 'lib_admin'@'::1';
GRANT library_analyst TO 'lib_analyst'@'localhost';
GRANT library_analyst TO 'lib_analyst'@'127.0.0.1';
GRANT library_analyst TO 'lib_analyst'@'::1';
GRANT library_dept_head TO 'head_engineering'@'localhost';
GRANT library_dept_head TO 'head_engineering'@'127.0.0.1';
GRANT library_dept_head TO 'head_engineering'@'::1';
GRANT library_dept_head TO 'head_business'@'localhost';
GRANT library_dept_head TO 'head_business'@'127.0.0.1';
GRANT library_dept_head TO 'head_business'@'::1';

-- A role only works once it is ACTIVE. Make each user's role active at login.
SET DEFAULT ROLE library_admin FOR 'lib_admin'@'localhost';
SET DEFAULT ROLE library_admin FOR 'lib_admin'@'127.0.0.1';
SET DEFAULT ROLE library_admin FOR 'lib_admin'@'::1';
SET DEFAULT ROLE library_analyst FOR 'lib_analyst'@'localhost';
SET DEFAULT ROLE library_analyst FOR 'lib_analyst'@'127.0.0.1';
SET DEFAULT ROLE library_analyst FOR 'lib_analyst'@'::1';
SET DEFAULT ROLE library_dept_head FOR 'head_engineering'@'localhost';
SET DEFAULT ROLE library_dept_head FOR 'head_engineering'@'127.0.0.1';
SET DEFAULT ROLE library_dept_head FOR 'head_engineering'@'::1';
SET DEFAULT ROLE library_dept_head FOR 'head_business'@'localhost';
SET DEFAULT ROLE library_dept_head FOR 'head_business'@'127.0.0.1';
SET DEFAULT ROLE library_dept_head FOR 'head_business'@'::1';

-- ---------------------------------------------------------------
-- Proof it worked: who has which role, and what the analyst may do
-- ---------------------------------------------------------------
SELECT user, host, default_role FROM mysql.user
WHERE user IN ('lib_admin', 'lib_analyst', 'head_engineering', 'head_business');

SHOW GRANTS FOR library_analyst;
