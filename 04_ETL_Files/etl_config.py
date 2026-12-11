"""
etl_config.py
Central settings for the ETL pipeline. Every other ETL script imports
from here, so if something changes (password, folder) we edit ONE file.

XAMPP default: user "root" with an EMPTY password.
If you set a password, put it in DB_PASSWORD below.
(For the security document: in production the password would come from
an environment variable or secrets manager, never from source code.)
"""
import os

# ---- Database connection -------------------------------------------------
DB_HOST = "localhost"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = ""            # XAMPP default = empty
DB_NAME = "library_dw"

# ---- Folders -------------------------------------------------------------
# Folder that contains this file = 04_ETL_Files
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Source data lives next to it (one level up): ../09_Source_Data
# Adjust this line if your folders are arranged differently.
SOURCE_DIR = os.path.join(os.path.dirname(BASE_DIR), "09_Source_Data")
