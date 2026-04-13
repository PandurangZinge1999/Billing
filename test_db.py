# test_db.py - SQLAlchemy 2.0 compatible
from app import app
from models import db, Customer, ItemMaster, UserCustomerMap, User
from sqlalchemy import text

with app.app_context():
    print("DB URI:", app.config.get('SQLALCHEMY_DATABASE_URI'))

    # Check PRAGMA foreign_keys
    try:
        with db.engine.connect() as conn:
            fk = conn.execute(text("PRAGMA foreign_keys;")).fetchall()
        print("PRAGMA foreign_keys:", fk)
    except Exception as e:
        print("Error reading PRAGMA foreign_keys:", repr(e))

    # Customer count
    try:
        print("Customer count:", Customer.query.count())
    except Exception as e:
        print("Customer query error:", repr(e))

    # ItemMaster count
    try:
        print("ItemMaster count:", ItemMaster.query.count())
    except Exception as e:
        print("ItemMaster query error:", repr(e))

    # UserCustomerMap count
    try:
        print("UserCustomerMap count:", UserCustomerMap.query.count())
    except Exception as e:
        print("UserCustomerMap query error:", repr(e))

    # Sample IDs
    try:
        u = User.query.first()
        c = Customer.query.first()
        print("Sample user id:", getattr(u,'id',None), "Sample customer id:", getattr(c,'id',None))
    except Exception as e:
        print("Sample id fetch error:", repr(e))
