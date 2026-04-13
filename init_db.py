# init_db.py
import os
from app import app, db, create_default_admin

def main():
    # print working dir & app path for debugging
    print("Current working directory:", os.getcwd())
    print("app.py location:", os.path.abspath(os.path.dirname(__file__)))

    # show the configured DB URI (absolute path from app config)
    db_uri = app.config.get("SQLALCHEMY_DATABASE_URI")
    print("Using database URI:", db_uri)

    # ensure directory exists
    # For sqlite:///absolute/path/billing.db -> extract directory
    try:
        db_path = db_uri.replace("sqlite:///", "")
        db_dir = os.path.dirname(db_path)
        if not os.path.exists(db_dir):
            print("Creating DB directory:", db_dir)
            os.makedirs(db_dir, exist_ok=True)
    except Exception as e:
        print("Warning: could not parse DB URI directory:", e)

    with app.app_context():
        print("Inside Flask app context. Creating tables...")
        try:
            db.create_all()
            print("db.create_all() completed.")
        except Exception as e:
            print("ERROR during db.create_all():", repr(e))
            raise

        # create default admin if none exists
        try:
            create_default_admin()
        except Exception as e:
            print("create_default_admin() error (non-fatal):", repr(e))

    print("init_db.py finished. If no errors above, database and tables should exist.")

if __name__ == "__main__":
    main()
