-- =====================================================================
-- 01_create_database.sql
-- Project : University Library Analytics Data Warehouse
-- Purpose : Create the warehouse database.
-- Naming  : In MySQL, "schema" and "database" mean the same thing.
--           We use ONE database and separate layers by table prefix:
--               stg_   = staging tables (raw data waiting room)
--               dim_   = dimension tables (who / what / when / where)
--               fact_  = fact tables (events and numbers)
-- Safe to re-run: IF NOT EXISTS prevents errors and never deletes data.
-- =====================================================================

-- utf8mb4 = supports all characters (names, accents, symbols)
-- unicode_ci = sorting/searching that ignores upper/lower case
CREATE DATABASE IF NOT EXISTS library_dw
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

-- Tell MySQL: "all following commands apply to this database"
USE library_dw;

-- Proof that it worked: shows the database we are currently inside
SELECT DATABASE() AS current_database;
