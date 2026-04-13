# show_db_path.py
import os
from app import app  # assumes your Flask app instance is named `app` in app.py

uri = app.config.get('SQLALCHEMY_DATABASE_URI')
print("SQLALCHEMY_DATABASE_URI =", uri)
if uri and uri.startswith("sqlite"):
    # convert sqlite:///instance/billing.db or sqlite:////abs/path into a filesystem path
    path = uri.replace("sqlite:///", "").replace("sqlite://", "")
    print("Filesystem path (best effort):", os.path.abspath(path))
else:
    print("Not using sqlite or URI missing.")
