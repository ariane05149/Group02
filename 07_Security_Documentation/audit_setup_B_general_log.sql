-- =====================================================================
-- audit_setup_B_general_log.sql   (FALLBACK if option A does not work)
-- Uses MariaDB's built-in general query log, stored in a TABLE
-- (mysql.general_log) so you can search it with SQL.
-- It records EVERY statement, so it is heavy: fine for a demo,
-- not for production (production should use option A).
-- Run as root:   mysql -u root
-- =====================================================================

SET GLOBAL log_output = 'TABLE';
SET GLOBAL general_log = 'ON';

-- Proof it worked
SHOW GLOBAL VARIABLES LIKE 'general_log';

-- After some queries have run, look at the latest entries:
--   WHO = user_host, WHEN = event_time, WHAT = argument
SELECT event_time, user_host, LEFT(argument, 90) AS statement
FROM mysql.general_log
WHERE command_type = 'Query'
ORDER BY event_time DESC
LIMIT 15;

-- Switch it OFF when you finish the demo (it grows quickly):
--   SET GLOBAL general_log = 'OFF';
