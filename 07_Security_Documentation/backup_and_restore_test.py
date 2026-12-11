"""
backup_and_restore_test.py
BACKUP + RECOVERY TEST for the library_dw warehouse.

What it does
  1. BACKUP   : makes a full copy of the warehouse (tables, data, views, keys)
                with mysqldump into backups/library_dw_<date_time>.sql
  2. CHECKSUM : records a SHA-256 fingerprint of the backup file
                (proves later that the file was not damaged or changed)
  3. RESTORE  : loads the backup into a SEPARATE test database
                (library_dw_restore_test) - your real data is never touched
  4. VERIFY   : compares row counts of every table AND the control totals
                (loan days, downloads, booking hours) between original and restore
  5. REPORT   : writes backup_restore_report.txt with the measured times
                (this answers "how quickly can you recover?")
  6. CLEANUP  : drops the test database, keeps the newest 7 backup files

Run:           python backup_and_restore_test.py
Backup only:   python backup_and_restore_test.py --backup-only
               (this is the mode you would schedule every night)
"""
import hashlib
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "04_ETL_Files"))
try:
    import etl_config as cfg
except ImportError:
    print("Cannot find etl_config.py. Folders 04_ETL_Files and "
          "07_Security_Documentation must be side by side.")
    sys.exit(1)
import pymysql

MYSQL_BIN = r"C:\xampp\mysql\bin"       # folder holding mysqldump.exe and mysql.exe
TEST_DB = "library_dw_restore_test"     # temporary database for the restore test
KEEP = 7                                # how many backup files to keep
BACKUP_DIR = os.path.join(HERE, "backups")
REPORT = os.path.join(HERE, "backup_restore_report.txt")

CONTROL_TOTALS = [("fact_book_loan", "loan_days"),
                  ("fact_digital_download", "download_count"),
                  ("fact_room_booking", "duration_hours")]


def find_tool(name):
    path = os.path.join(MYSQL_BIN, name + ".exe")
    if os.path.exists(path):
        return path
    return shutil.which(name)


def tool_env():
    env = os.environ.copy()
    if cfg.DB_PASSWORD:
        env["MYSQL_PWD"] = cfg.DB_PASSWORD      # keeps the password off the command line
    return env


def base_args(tool):
    return [tool, "-h", "127.0.0.1", "-P", str(cfg.DB_PORT), "-u", cfg.DB_USER]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def connect(database=None):
    return pymysql.connect(host=cfg.DB_HOST, port=cfg.DB_PORT, user=cfg.DB_USER,
                           password=cfg.DB_PASSWORD, database=database,
                           charset="utf8mb4")


def table_counts(conn, db):
    with conn.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = %s AND table_type = 'BASE TABLE' "
                    "ORDER BY table_name", (db,))
        names = [r[0] for r in cur.fetchall()]
        counts = {}
        for name in names:
            cur.execute(f"SELECT COUNT(*) FROM `{db}`.`{name}`")
            counts[name] = cur.fetchone()[0]
    return counts


def totals(conn, db):
    out = {}
    with conn.cursor() as cur:
        for table, column in CONTROL_TOTALS:
            cur.execute(f"SELECT COALESCE(SUM({column}), 0) FROM `{db}`.`{table}`")
            out[f"{table}.{column}"] = round(float(cur.fetchone()[0]), 1)
    return out


def rotate():
    files = sorted(f for f in os.listdir(BACKUP_DIR)
                   if f.startswith("library_dw_") and f.endswith(".sql"))
    removed = []
    for old in files[:-KEEP]:
        os.remove(os.path.join(BACKUP_DIR, old))
        removed.append(old)
    return removed


def main():
    backup_only = "--backup-only" in sys.argv
    dump_tool, mysql_tool = find_tool("mysqldump"), find_tool("mysql")
    if not dump_tool or not mysql_tool:
        print("Cannot find mysqldump.exe / mysql.exe.")
        print("Edit MYSQL_BIN at the top of this file (XAMPP: C:\\xampp\\mysql\\bin).")
        sys.exit(1)
    if TEST_DB == cfg.DB_NAME:
        print("Safety stop: the test database must differ from the real one.")
        sys.exit(1)

    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = os.path.join(BACKUP_DIR, f"library_dw_{stamp}.sql")
    lines = [f"Backup and recovery test - {datetime.now():%Y-%m-%d %H:%M:%S}", ""]

    def say(text=""):
        print(text)
        lines.append(text)

    # ---- 1. BACKUP
    say("=== 1. BACKUP ===")
    t0 = time.perf_counter()
    result = subprocess.run(
        base_args(dump_tool) + ["--single-transaction", "--routines", "--triggers",
                                "--events", "--default-character-set=utf8mb4",
                                f"--result-file={backup_file}", cfg.DB_NAME],
        env=tool_env(), capture_output=True, text=True)
    backup_seconds = time.perf_counter() - t0
    if result.returncode != 0 or not os.path.exists(backup_file):
        say("BACKUP FAILED: " + result.stderr.strip())
        open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
        sys.exit(1)
    size_mb = os.path.getsize(backup_file) / (1024 * 1024)
    digest = sha256(backup_file)
    say(f"File     : {backup_file}")
    say(f"Size     : {size_mb:.2f} MB")
    say(f"Time     : {backup_seconds:.1f} seconds")
    say(f"SHA-256  : {digest}")
    removed = rotate()
    if removed:
        say(f"Old backups removed (keeping newest {KEEP}): {len(removed)}")

    if backup_only:
        say("\nBackup-only mode: restore test skipped.")
        open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
        return

    # ---- 2. RESTORE into a separate test database
    say("\n=== 2. RESTORE (into the test database, real data untouched) ===")
    admin = connect()
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
        cur.execute(f"CREATE DATABASE `{TEST_DB}` CHARACTER SET utf8mb4 "
                    f"COLLATE utf8mb4_unicode_ci")
    t1 = time.perf_counter()
    with open(backup_file, "rb") as sql_in:
        result = subprocess.run(
            base_args(mysql_tool) + ["--default-character-set=utf8mb4", TEST_DB],
            env=tool_env(), stdin=sql_in, capture_output=True, text=True)
    restore_seconds = time.perf_counter() - t1
    if result.returncode != 0:
        say("RESTORE FAILED: " + result.stderr.strip())
        open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
        sys.exit(1)
    say(f"Restore time: {restore_seconds:.1f} seconds")

    # ---- 3. VERIFY
    say("\n=== 3. VERIFY: original vs restored ===")
    conn = connect()
    original, restored = table_counts(conn, cfg.DB_NAME), table_counts(conn, TEST_DB)
    all_ok = True
    say(f"{'table':<26}{'original':>10}{'restored':>10}  check")
    say("-" * 56)
    for name in sorted(original):
        ok = original[name] == restored.get(name)
        all_ok = all_ok and ok
        say(f"{name:<26}{original[name]:>10}{restored.get(name, 'MISSING'):>10}  "
            f"{'OK' if ok else 'MISMATCH'}")
    say("\nControl totals:")
    t_orig, t_rest = totals(conn, cfg.DB_NAME), totals(conn, TEST_DB)
    for key in t_orig:
        ok = abs(t_orig[key] - t_rest[key]) < 0.05
        all_ok = all_ok and ok
        say(f"  {key:<34}{t_orig[key]:>12,.1f}{t_rest[key]:>12,.1f}  "
            f"{'OK' if ok else 'MISMATCH'}")

    # ---- 4. CLEAN UP the test database
    with admin.cursor() as cur:
        cur.execute(f"DROP DATABASE IF EXISTS `{TEST_DB}`")
    conn.close()
    admin.close()

    say("\n=== RESULT ===")
    say("RESTORE TEST " + ("PASSED - the backup fully restores the warehouse."
                           if all_ok else "FAILED - investigate before relying on this backup."))
    say(f"Measured recovery time (backup file -> working database): "
        f"{restore_seconds:.1f} seconds for {size_mb:.2f} MB")
    open(REPORT, "w", encoding="utf-8").write("\n".join(lines))
    print("\nReport saved:", REPORT)


if __name__ == "__main__":
    main()
