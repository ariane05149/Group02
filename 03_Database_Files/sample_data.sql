-- =====================================================================
-- sample_data.sql
-- Project : University Library Analytics Data Warehouse (Group 2)
-- Purpose : A SMALL set of example rows so you can test the table
--           structure and the business queries WITHOUT running the ETL.
-- Run AFTER: 01 .. 05 SQL scripts (database, staging, dimensions, facts, indexes).
-- NOTE    : The full data (3,000 loans, 2,500 downloads, 2,000 bookings)
--           is loaded by the Python ETL scripts in 04_ETL_Files.
--           These rows are invented examples; they do not belong to real students.
-- WARNING : Run this ONLY on an empty or test copy of the warehouse. If you run it
--           after the full ETL it ADDS these example rows to the real totals.
--           (Student levels use the same values as student_master: Undergraduate / Graduate.)
-- Safe to re-run: INSERT IGNORE skips rows that already exist.
-- =====================================================================
USE library_dw;

-- ---- dimension rows (date, students, books, resources) --------------
INSERT IGNORE INTO dim_date (date_key, full_date, day_of_month, day_name, day_of_week, week_of_year, month_num, month_name, quarter_num, calendar_year, is_weekend) VALUES
 (20240115,'2024-01-15',15,'Monday',1,3,1,'January',1,2024,0),
 (20240210,'2024-02-10',10,'Saturday',6,6,2,'February',1,2024,1),
 (20240315,'2024-03-15',15,'Friday',5,11,3,'March',1,2024,0),
 (20240316,'2024-03-16',16,'Saturday',6,11,3,'March',1,2024,1);

INSERT IGNORE INTO dim_student (student_id, student_id_masked, student_level) VALUES
 ('STU-2024-001','STU-****-001','Undergraduate'),
 ('STU-2024-002','STU-****-002','Graduate'),
 ('STU-2024-003','STU-****-003','Undergraduate');

INSERT IGNORE INTO dim_book (book_isbn, book_category) VALUES
 ('978-0134685991','Textbook'),
 ('978-1111111111','Fiction'),
 ('978-2222222222','Reference');

INSERT IGNORE INTO dim_digital_resource (resource_title, resource_type) VALUES
 ('Sample E-book A','E-book'),
 ('Sample Journal B','Journal');

-- ---- fact rows (use sub-selects so keys are always correct) ---------
INSERT IGNORE INTO fact_book_loan
 (transaction_id, checkout_date_key, return_date_key, student_key, book_key, department_key, loan_count, loan_days, is_returned)
SELECT 900001, 20240115, 20240210,
       (SELECT student_key FROM dim_student WHERE student_id='STU-2024-001'),
       (SELECT book_key FROM dim_book WHERE book_isbn='978-0134685991' AND book_category='Textbook'),
       (SELECT department_key FROM dim_department WHERE department_name='Computer Science'), 1, 26, 1;

INSERT IGNORE INTO fact_book_loan
 (transaction_id, checkout_date_key, return_date_key, student_key, book_key, department_key, loan_count, loan_days, is_returned)
SELECT 900002, 20240315, -1,   -- -1 = not returned yet
       (SELECT student_key FROM dim_student WHERE student_id='STU-2024-002'),
       (SELECT book_key FROM dim_book WHERE book_isbn='978-1111111111'),
       (SELECT department_key FROM dim_department WHERE department_name='Engineering'), 1, NULL, 0;

INSERT INTO fact_digital_download
 (date_key, resource_key, user_type_key, department_key, download_count, duration_minutes, is_duration_missing)
SELECT 20240316,
       (SELECT resource_key FROM dim_digital_resource WHERE resource_title='Sample E-book A'),
       (SELECT user_type_key FROM dim_user_type WHERE user_type_name='Student'),
       (SELECT department_key FROM dim_department WHERE department_name='Engineering'), 5, 45, 0
WHERE NOT EXISTS (SELECT 1 FROM fact_digital_download f
                  JOIN dim_digital_resource r ON r.resource_key=f.resource_key
                  WHERE r.resource_title='Sample E-book A' AND f.date_key=20240316);

INSERT IGNORE INTO fact_room_booking
 (booking_id, date_key, student_key, room_key, time_slot_key, department_key, purpose, booking_count, duration_hours)
SELECT 950001, 20240315,
       (SELECT student_key FROM dim_student WHERE student_id='STU-2024-003'),
       (SELECT room_key FROM dim_room WHERE room_number='R101'),
       (SELECT time_slot_key FROM dim_time_slot WHERE slot_name='Morning'),
       (SELECT department_key FROM dim_department WHERE department_name='Business'), 'Study', 1, 2.0;

-- a walk-in booking: student_key -1 = UNKNOWN
INSERT IGNORE INTO fact_room_booking
 (booking_id, date_key, student_key, room_key, time_slot_key, department_key, purpose, booking_count, duration_hours)
SELECT 950002, 20240316, -1,
       (SELECT room_key FROM dim_room WHERE room_number='R201'),
       (SELECT time_slot_key FROM dim_time_slot WHERE slot_name='Evening'), -1, 'Meeting', 1, 1.5;

-- ---- proof it worked -------------------------------------------------
SELECT 'fact_book_loan' AS table_name, COUNT(*) AS rows_now FROM fact_book_loan
UNION ALL SELECT 'fact_digital_download', COUNT(*) FROM fact_digital_download
UNION ALL SELECT 'fact_room_booking', COUNT(*) FROM fact_room_booking;
