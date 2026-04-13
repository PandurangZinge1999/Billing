import os
import sqlite3
import shutil
from datetime import datetime

# ---------------------------------------------------
# Path Setup (Use database inside the instance folder)
# ---------------------------------------------------
DB_PATH = os.path.join(os.path.dirname(__file__), 'instance', 'billing.db')
DB_PATH = os.path.abspath(DB_PATH)

print(f"Using database: {DB_PATH}")

# ---------------------------------------------------
# Safety Check - Make sure DB exists
# ---------------------------------------------------
if not os.path.exists(DB_PATH):
    print("ERROR: Database file not found at", DB_PATH)
    print("Please run your Flask app once (python app.py) to create it.")
    exit(1)

# ---------------------------------------------------
# Backup existing database before making changes
# ---------------------------------------------------
backup_name = f"billing_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
backup_path = os.path.join(os.path.dirname(DB_PATH), backup_name)
shutil.copy2(DB_PATH, backup_path)
print(f"Backup created at: {backup_path}")

# ---------------------------------------------------
# Connect to database
# ---------------------------------------------------
conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# ---------------------------------------------------
# Show existing table columns
# ---------------------------------------------------
cur.execute("PRAGMA table_info(customer)")
columns = [col[1] for col in cur.fetchall()]
print("\nCurrent customer table columns:")
for col in columns:
    print(" -", col)

# ---------------------------------------------------
# Columns to add if missing
# ---------------------------------------------------
new_columns = {
    "state": "TEXT",
    "city": "TEXT",
    "gst_number": "TEXT",
    "pincode": "TEXT"
}

# ---------------------------------------------------
# Add any missing columns dynamically
# ---------------------------------------------------
for column, col_type in new_columns.items():
    if column not in columns:
        print(f"Adding column '{column}' ({col_type}) ...")
        cur.execute(f"ALTER TABLE customer ADD COLUMN {column} {col_type}")
        conn.commit()
        print(f"✅ Column '{column}' added successfully.")
    else:
        print(f"⚠️ Column '{column}' already exists — skipping.")

# ---------------------------------------------------
# Show final table columns
# ---------------------------------------------------
cur.execute("PRAGMA table_info(customer)")
final_columns = [col[1] for col in cur.fetchall()]
print("\n✅ Updated customer table columns:")
for col in final_columns:
    print(" -", col)

conn.close()
print("\nAll done! You can now restart your Flask app (python app.py).")
