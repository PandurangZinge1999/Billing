# create_db.py
from app import app, db   # expects your Flask app instance is named `app` in app.py
# from models import *    # optional: import models if they are defined separately

with app.app_context():
    db.create_all()
    print("✅ database and tables created at:", app.config.get('SQLALCHEMY_DATABASE_URI'))
