import os
import shutil
import sqlite3
from datetime import datetime

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.path.join(BASE_DIR, 'instance', 'billing.db')
DB_PATH = os.path.abspath(DB_PATH)

if not os.path.exists(DB_PATH):
    raise SystemExit(f"Database not found at {DB_PATH} — run your app or check config first.")

# backup
bak = DB_PATH + f".bak.{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
shutil.copy2(DB_PATH, bak)
print("Backup created:", bak)

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()

# check column exists
cur.execute("PRAGMA table_info('invoice')")
cols = [r[1] for r in cur.fetchall()]
if 'invoice_number' in cols:
    print("Column 'invoice_number' already exists. Exiting.")
    conn.close()
    raise SystemExit(0)

# add column
print("Adding column 'invoice_number' ...")
cur.execute("ALTER TABLE invoice ADD COLUMN invoice_number TEXT")
conn.commit()

# populate invoice_number for existing rows
cur.execute("SELECT id, date FROM invoice ORDER BY id")
rows = cur.fetchall()
# ...existing code...
for r in rows:
    iid, date_val = r

    # robustly extract year from whatever form 'date' is stored in (str, datetime, timestamp)
    year = None
    if date_val:
        # sqlite may return a string like '2025-11-20' or '2025-11-20 07:40:35.291164'
        if isinstance(date_val, str):
            try:
                year = datetime.fromisoformat(date_val).year
            except Exception:
                try:
                    year = datetime.strptime(date_val.split(' ')[0], "%Y-%m-%d").year
                except Exception:
                    year = datetime.utcnow().year
        elif isinstance(date_val, (int, float)):
            try:
                year = datetime.utcfromtimestamp(date_val).year
            except Exception:
                year = datetime.utcnow().year
        elif isinstance(date_val, datetime):
            year = date_val.year
        else:
            year = datetime.utcnow().year
    else:
        year = datetime.utcnow().year

    inv_num = f"INV{year}-{int(iid):06d}"
    cur.execute("UPDATE invoice SET invoice_number = ? WHERE id = ?", (inv_num, iid))
# ...existing code...


# try to add unique index (will fail if duplicates exist)
try:
    cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_invoice_invoice_number ON invoice(invoice_number)")
    conn.commit()
    print("Unique index created on invoice_number (if possible).")
except Exception as e:
    print("Could not create unique index:", e)

conn.close()
print("Done. Restart your Flask app.")