-- =====================================================================
-- audit_setup_A_plugin.sql   (try this one FIRST)
-- Turns on the MariaDB Audit Plugin. It writes one line to a log file for
-- every login and every query: WHO, WHEN, FROM WHERE, WHAT.
-- Run as root:   mysql -u root
-- If the INSTALL line fails (plugin file missing), use
-- audit_setup_B_general_log.sql instead.
-- =====================================================================

INSTALL PLUGIN IF NOT EXISTS server_audit SONAME 'server_audit';

-- CONNECT = logins/logouts, QUERY = every SQL statement
SET GLOBAL server_audit_events = 'CONNECT,QUERY';
SET GLOBAL server_audit_logging = ON;

-- Proof it worked (server_audit_logging must say ON)
SHOW GLOBAL VARIABLES LIKE 'server_audit_logging';
SHOW GLOBAL VARIABLES LIKE 'server_audit_events';
SHOW GLOBAL VARIABLES LIKE 'server_audit_file_path';

-- The log file is created in the MySQL data folder:
--   C:\xampp\mysql\data\server_audit.log
-- Read the last lines in PowerShell:
--   Get-Content C:\xampp\mysql\data\server_audit.log -Tail 20
--
-- TO KEEP IT ON AFTER A RESTART, add these 3 lines under [mysqld] in
-- C:\xampp\mysql\bin\my.ini (XAMPP panel: MySQL > Config > my.ini):
--   plugin_load_add = server_audit
--   server_audit_logging = ON
--   server_audit_events = CONNECT,QUERY
