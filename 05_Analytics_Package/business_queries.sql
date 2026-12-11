-- =====================================================================
-- business_queries.sql
-- University Library Analytics Data Warehouse
-- Answers the PDF's business questions 1-10 (Level 1 + Level 2 OLAP).
-- Run each query on its own (copy it, paste it, execute it).
-- Tested against MariaDB 10.4 (XAMPP). Requires window functions + CTEs.
-- =====================================================================

USE library_dw;

-- =====================================================================
-- THE OLAP CUBE  (a virtual cube = a VIEW over the three stars)
-- Grain : one row per DAY per DEPARTMENT
-- Measures (3): book_loans, digital_downloads, room_bookings
-- Dimensions : dim_date (via date_key), dim_department (via department_key)
-- It combines all three fact tables through the shared (conformed)
-- dimensions, which is what makes cross-service comparison possible.
-- Loans are placed on their CHECKOUT date.
-- =====================================================================
CREATE OR REPLACE VIEW v_daily_usage AS
SELECT date_key, department_key,
       SUM(book_loans)        AS book_loans,
       SUM(digital_downloads) AS digital_downloads,
       SUM(room_bookings)     AS room_bookings
FROM (
    SELECT checkout_date_key AS date_key, department_key,
           SUM(loan_count) AS book_loans,
           0 AS digital_downloads, 0 AS room_bookings
    FROM fact_book_loan
    GROUP BY checkout_date_key, department_key
    UNION ALL
    SELECT date_key, department_key,
           0, SUM(download_count), 0
    FROM fact_digital_download
    GROUP BY date_key, department_key
    UNION ALL
    SELECT date_key, department_key,
           0, 0, SUM(booking_count)
    FROM fact_room_booking
    GROUP BY date_key, department_key
) AS all_services
GROUP BY date_key, department_key;


-- #####################################################################
-- LEVEL 1: BASIC REPORTING
-- #####################################################################

-- ---------------------------------------------------------------------
-- Q1  Monthly usage trends: books vs digital vs rooms, month by month
-- Business question 1 | Technique: join to conformed dim_date, GROUP BY
-- Note: loans and bookings are COUNTS of events, downloads are the SUM
--       of download_count, so compare the TREND of each line, not sizes.
-- ---------------------------------------------------------------------
SELECT d.calendar_year, d.month_num, d.month_name,
       SUM(v.book_loans)        AS book_loans,
       SUM(v.digital_downloads) AS digital_downloads,
       SUM(v.room_bookings)     AS room_bookings
FROM v_daily_usage v
JOIN dim_date d ON d.date_key = v.date_key
GROUP BY d.calendar_year, d.month_num, d.month_name
ORDER BY d.calendar_year, d.month_num;

-- ---------------------------------------------------------------------
-- Q1b Month-over-month % change (uses the LAG window function)
-- LAG(x) = "the value of x in the PREVIOUS row" (previous month)
-- ---------------------------------------------------------------------
WITH monthly AS (
    SELECT d.calendar_year, d.month_num,
           SUM(v.book_loans)        AS book_loans,
           SUM(v.digital_downloads) AS digital_downloads,
           SUM(v.room_bookings)     AS room_bookings
    FROM v_daily_usage v
    JOIN dim_date d ON d.date_key = v.date_key
    GROUP BY d.calendar_year, d.month_num
)
SELECT calendar_year, month_num,
       book_loans,
       ROUND(100.0 * (book_loans - LAG(book_loans) OVER (ORDER BY calendar_year, month_num))
             / NULLIF(LAG(book_loans) OVER (ORDER BY calendar_year, month_num), 0), 1)
             AS loans_change_pct,
       digital_downloads,
       ROUND(100.0 * (digital_downloads - LAG(digital_downloads) OVER (ORDER BY calendar_year, month_num))
             / NULLIF(LAG(digital_downloads) OVER (ORDER BY calendar_year, month_num), 0), 1)
             AS downloads_change_pct,
       room_bookings,
       ROUND(100.0 * (room_bookings - LAG(room_bookings) OVER (ORDER BY calendar_year, month_num))
             / NULLIF(LAG(room_bookings) OVER (ORDER BY calendar_year, month_num), 0), 1)
             AS bookings_change_pct
FROM monthly
ORDER BY calendar_year, month_num;

-- ---------------------------------------------------------------------
-- Q2  Rank departments by total library usage
-- Business question 2 | Technique: CTEs + RANK() window function
-- The three services use different units (downloads are far more
-- numerous than loans), so adding raw numbers would let downloads
-- dominate. Instead each department's SHARE of each service's total is
-- averaged into a "usage index", then departments are ranked on it.
-- 'Unknown' department (walk-in bookings) is excluded from the ranking.
-- ---------------------------------------------------------------------
WITH dept_usage AS (
    SELECT dep.department_name,
           SUM(v.book_loans)        AS loans,
           SUM(v.digital_downloads) AS downloads,
           SUM(v.room_bookings)     AS bookings
    FROM v_daily_usage v
    JOIN dim_department dep ON dep.department_key = v.department_key
    WHERE dep.department_key <> -1
    GROUP BY dep.department_name
),
scored AS (
    SELECT department_name, loans, downloads, bookings,
           ROUND(100.0 * ( loans     * 1.0 / SUM(loans)     OVER ()
                         + downloads * 1.0 / SUM(downloads) OVER ()
                         + bookings  * 1.0 / SUM(bookings)  OVER () ) / 3, 2) AS usage_index_pct
    FROM dept_usage
)
SELECT RANK() OVER (ORDER BY usage_index_pct DESC) AS overall_rank,
       department_name, loans, downloads, bookings, usage_index_pct
FROM scored
ORDER BY overall_rank;

-- ---------------------------------------------------------------------
-- Q3  Peak times: busiest DAY and TIME SLOT for study rooms
-- Business question 3 | Technique: conditional aggregation (a heat map)
-- Reading: each cell = bookings for that day x slot. Biggest = peak.
-- ---------------------------------------------------------------------
SELECT d.day_of_week, d.day_name,
       SUM(CASE WHEN s.slot_name = 'Morning'   THEN f.booking_count ELSE 0 END) AS morning,
       SUM(CASE WHEN s.slot_name = 'Afternoon' THEN f.booking_count ELSE 0 END) AS afternoon,
       SUM(CASE WHEN s.slot_name = 'Evening'   THEN f.booking_count ELSE 0 END) AS evening,
       SUM(f.booking_count) AS total_bookings
FROM fact_room_booking f
JOIN dim_date d      ON d.date_key = f.date_key
JOIN dim_time_slot s ON s.time_slot_key = f.time_slot_key
GROUP BY d.day_of_week, d.day_name
ORDER BY d.day_of_week;

-- Q3b Which time slot is busiest overall?
SELECT s.slot_name, SUM(f.booking_count) AS bookings, SUM(f.duration_hours) AS hours_booked
FROM fact_room_booking f
JOIN dim_time_slot s ON s.time_slot_key = f.time_slot_key
GROUP BY s.slot_name
ORDER BY bookings DESC;

-- ---------------------------------------------------------------------
-- Q4a Top 10 most borrowed books
-- Business question 4 | Technique: GROUP BY + ORDER BY + LIMIT
-- (the second ORDER BY column makes ties come out in a stable order)
-- ---------------------------------------------------------------------
SELECT b.book_isbn, SUM(f.loan_count) AS times_borrowed
FROM fact_book_loan f
JOIN dim_book b ON b.book_key = f.book_key
GROUP BY b.book_isbn
ORDER BY times_borrowed DESC, b.book_isbn
LIMIT 10;

-- Q4b Top 10 most downloaded journals
SELECT r.resource_title, SUM(f.download_count) AS total_downloads
FROM fact_digital_download f
JOIN dim_digital_resource r ON r.resource_key = f.resource_key
WHERE r.resource_type = 'Journal'
GROUP BY r.resource_title
ORDER BY total_downloads DESC, r.resource_title
LIMIT 10;

-- ---------------------------------------------------------------------
-- Q5  Average loan duration by department and book category
-- Business question 5 | Only RETURNED loans count: an unreturned book
-- has no final duration yet (loan_days is NULL).
-- ---------------------------------------------------------------------
SELECT dep.department_name, b.book_category,
       COUNT(*)                   AS returned_loans,
       ROUND(AVG(f.loan_days), 1) AS avg_loan_days,
       MIN(f.loan_days)           AS shortest,
       MAX(f.loan_days)           AS longest
FROM fact_book_loan f
JOIN dim_department dep ON dep.department_key = f.department_key
JOIN dim_book b         ON b.book_key = f.book_key
WHERE f.is_returned = 1
GROUP BY dep.department_name, b.book_category
ORDER BY dep.department_name, avg_loan_days DESC;

-- Q5b Same metric, summarised by department only
SELECT dep.department_name,
       COUNT(*) AS returned_loans,
       ROUND(AVG(f.loan_days), 1) AS avg_loan_days
FROM fact_book_loan f
JOIN dim_department dep ON dep.department_key = f.department_key
WHERE f.is_returned = 1
GROUP BY dep.department_name
ORDER BY avg_loan_days DESC;


-- #####################################################################
-- LEVEL 2: OLAP OPERATIONS
-- #####################################################################

-- ---------------------------------------------------------------------
-- Q6  DRILL-DOWN: Year -> Quarter -> Month -> Day
-- Business question 6. (The PDF says "yearly revenue"; a library has no
-- revenue, so we drill down on USAGE.) Each query goes ONE LEVEL DEEPER
-- and focuses on one member chosen from the level above.
-- ---------------------------------------------------------------------
-- Q6a  Level 1: by YEAR
SELECT d.calendar_year,
       SUM(v.book_loans) AS book_loans, SUM(v.digital_downloads) AS digital_downloads,
       SUM(v.room_bookings) AS room_bookings
FROM v_daily_usage v JOIN dim_date d ON d.date_key = v.date_key
GROUP BY d.calendar_year
ORDER BY d.calendar_year;

-- Q6b  Level 2: drill into 2024 -> by QUARTER
SELECT d.calendar_year, d.quarter_num,
       SUM(v.book_loans) AS book_loans, SUM(v.digital_downloads) AS digital_downloads,
       SUM(v.room_bookings) AS room_bookings
FROM v_daily_usage v JOIN dim_date d ON d.date_key = v.date_key
WHERE d.calendar_year = 2024
GROUP BY d.calendar_year, d.quarter_num
ORDER BY d.quarter_num;

-- Q6c  Level 3: drill into 2024 Q1 -> by MONTH
SELECT d.month_num, d.month_name,
       SUM(v.book_loans) AS book_loans, SUM(v.digital_downloads) AS digital_downloads,
       SUM(v.room_bookings) AS room_bookings
FROM v_daily_usage v JOIN dim_date d ON d.date_key = v.date_key
WHERE d.calendar_year = 2024 AND d.quarter_num = 1
GROUP BY d.month_num, d.month_name
ORDER BY d.month_num;

-- Q6d  Level 4: drill into March 2024 -> by DAY
SELECT d.full_date, d.day_name,
       SUM(v.book_loans) AS book_loans, SUM(v.digital_downloads) AS digital_downloads,
       SUM(v.room_bookings) AS room_bookings
FROM v_daily_usage v JOIN dim_date d ON d.date_key = v.date_key
WHERE d.calendar_year = 2024 AND d.month_num = 3
GROUP BY d.full_date, d.day_name
ORDER BY d.full_date;

-- ---------------------------------------------------------------------
-- Q7  ROLL-UP: aggregate daily room bookings up to week and month
-- Business question 7 | Roll-up = the REVERSE of drill-down.
-- Week = week number counted from 1 January (week 1 = days 1-7).
-- ---------------------------------------------------------------------
-- Q7a  Day -> WEEK
SELECT d.calendar_year, d.week_of_year,
       MIN(d.full_date) AS week_starts,
       SUM(f.booking_count)  AS bookings,
       SUM(f.duration_hours) AS hours_booked
FROM fact_room_booking f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.calendar_year, d.week_of_year
ORDER BY d.calendar_year, d.week_of_year;

-- Q7b  Day -> MONTH
SELECT d.calendar_year, d.month_num, d.month_name,
       SUM(f.booking_count)  AS bookings,
       SUM(f.duration_hours) AS hours_booked
FROM fact_room_booking f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.calendar_year, d.month_num, d.month_name
ORDER BY d.calendar_year, d.month_num;

-- Q7c  ALL levels in ONE query with WITH ROLLUP:
--      rows with month = NULL are YEAR subtotals,
--      the row with year = NULL is the GRAND TOTAL.
SELECT d.calendar_year, d.month_num,
       SUM(f.booking_count)  AS bookings,
       SUM(f.duration_hours) AS hours_booked
FROM fact_room_booking f JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.calendar_year, d.month_num WITH ROLLUP;

-- ---------------------------------------------------------------------
-- Q8  SLICE: fix ONE dimension (time = Q1 2024), look at the rest
-- Business question 8
-- ---------------------------------------------------------------------
SELECT dep.department_name,
       SUM(v.book_loans) AS book_loans, SUM(v.digital_downloads) AS digital_downloads,
       SUM(v.room_bookings) AS room_bookings
FROM v_daily_usage v
JOIN dim_date d         ON d.date_key = v.date_key
JOIN dim_department dep ON dep.department_key = v.department_key
WHERE d.calendar_year = 2024 AND d.quarter_num = 1
GROUP BY dep.department_name
ORDER BY dep.department_name;

-- ---------------------------------------------------------------------
-- Q9  DICE: fix SEVERAL dimensions at once
-- Business question 9 | Engineering students' digital downloads in March
--   department = Engineering  AND  month = March
--   AND user type = Student or Graduate Student
-- ---------------------------------------------------------------------
SELECT d.calendar_year, ut.user_type_name, r.resource_type,
       SUM(f.download_count) AS downloads
FROM fact_digital_download f
JOIN dim_date d                ON d.date_key = f.date_key
JOIN dim_department dep        ON dep.department_key = f.department_key
JOIN dim_user_type ut          ON ut.user_type_key = f.user_type_key
JOIN dim_digital_resource r    ON r.resource_key = f.resource_key
WHERE dep.department_name = 'Engineering'
  AND d.month_num = 3
  AND ut.user_type_name IN ('Student', 'Graduate Student')
GROUP BY d.calendar_year, ut.user_type_name, r.resource_type
ORDER BY d.calendar_year, ut.user_type_name, r.resource_type;

-- ---------------------------------------------------------------------
-- Q10 PIVOT: resource types (columns) across departments (rows)
-- Business question 10 | Technique: SUM(CASE ...) turns row values into
-- columns, giving a matrix you can paste straight into a heat map.
-- ---------------------------------------------------------------------
SELECT dep.department_name,
       SUM(CASE WHEN r.resource_type = 'E-book'  THEN f.download_count ELSE 0 END) AS ebook_downloads,
       SUM(CASE WHEN r.resource_type = 'Journal' THEN f.download_count ELSE 0 END) AS journal_downloads,
       SUM(CASE WHEN r.resource_type = 'Article' THEN f.download_count ELSE 0 END) AS article_downloads,
       SUM(f.download_count) AS total_downloads
FROM fact_digital_download f
JOIN dim_department dep     ON dep.department_key = f.department_key
JOIN dim_digital_resource r ON r.resource_key = f.resource_key
GROUP BY dep.department_name
ORDER BY total_downloads DESC;
