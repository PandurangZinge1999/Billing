# create_admin.py
from app import app, db, User
from werkzeug.security import generate_password_hash

with app.app_context():
    if User.query.filter_by(username='admin').first():
        print("User 'admin' already exists.")
    else:
        u = User(username='admin', role='admin')
        u.password_hash = generate_password_hash('admin123')  # change default later
        db.session.add(u)
        db.session.commit()
        print("Created admin user -> username: admin  password: admin123")
