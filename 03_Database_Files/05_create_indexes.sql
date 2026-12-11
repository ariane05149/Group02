-- =====================================================================
-- 05_create_indexes.sql
-- Purpose : Add indexes that speed up the library's business queries.
-- Background (what is already indexed, for free):
--   * every PRIMARY KEY and UNIQUE KEY is indexed automatically
--   * every FOREIGN KEY column is indexed automatically (InnoDB)
-- So we only add indexes for COMBINATIONS of columns that our queries
-- filter or group by together. Each index costs disk space and makes
-- loading slightly slower, so we add only the ones that pay off.
-- Safe to re-run (IF NOT EXISTS).
-- =====================================================================

USE library_dw;

-- Roll-up / drill-down: Year -> Quarter -> Month on the calendar
CREATE INDEX IF NOT EXISTS idx_date_year_quarter_month
    ON dim_date (calendar_year, quarter_num, month_num);

-- "Average loan duration by department over time"
CREATE INDEX IF NOT EXISTS idx_loan_dept_date
    ON fact_book_loan (department_key, checkout_date_key);

-- "Digital downloads by department in a given period" (dice / slice)
CREATE INDEX IF NOT EXISTS idx_dl_date_dept
    ON fact_digital_download (date_key, department_key);

-- "Peak times": busiest slot per day
CREATE INDEX IF NOT EXISTS idx_rb_date_slot
    ON fact_room_booking (date_key, time_slot_key);

-- "Most popular rooms" and room usage over time
CREATE INDEX IF NOT EXISTS idx_rb_room_date
    ON fact_room_booking (room_key, date_key);

-- Staging: speeds up duplicate detection and the department lookup
CREATE INDEX IF NOT EXISTS idx_stg_book_txn
    ON stg_book_transactions (TransactionID);

CREATE INDEX IF NOT EXISTS idx_stg_master_student
    ON stg_student_master (StudentID);

-- ---------------------------------------------------------------
-- Proof it worked. Expected: 7 rows (one per index created above)
-- ---------------------------------------------------------------
SELECT TABLE_NAME AS table_name,
       INDEX_NAME AS index_name,
       GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS indexed_columns
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = 'library_dw'
  AND INDEX_NAME LIKE 'idx\_%'
GROUP BY TABLE_NAME, INDEX_NAME
ORDER BY TABLE_NAME, INDEX_NAME;
