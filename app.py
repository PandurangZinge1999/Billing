# app.py - Complete billing app (uses models.py for model definitions)
import os
import re
import decimal
from decimal import Decimal
from datetime import datetime, timedelta
from functools import wraps
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from flask import (
    Flask, render_template, request, redirect, url_for, flash, abort, jsonify,Response,
        
)
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.utils import secure_filename

# Optional: Pillow for image resizing
try:
    from PIL import Image
except Exception:
    Image = None

# Optional: amount->words
try:
    from num2words import num2words
except Exception:
    num2words = None

# Import models and db (models.py must exist in same folder)
from models import (
    db,
    User,
    Customer,
    Product,
    user_customers,
    Invoice,
    InvoiceItem,
    ItemMaster,
    UserCustomerMap,
    StockAdjustment
)

# -------------------------
# App & DB setup
# -------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

app = Flask(__name__, instance_path=INSTANCE_DIR, instance_relative_config=True)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-this')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
    'DATABASE_URL',
    "sqlite:///" + os.path.join(INSTANCE_DIR, "billing.db")
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# initialize db from models.py
db.init_app(app)

from flask_migrate import Migrate
migrate = Migrate(app, db)

# -------------------------------------------
# ENABLE FOREIGN KEY ENFORCEMENT FOR SQLITE
# -------------------------------------------
from sqlalchemy import event
from sqlalchemy.engine import Engine
import sqlite3

@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()
# -------------------------------------------

# make some builtins available to Jinja
app.jinja_env.globals.update(enumerate=enumerate)

# -------------------------
# Login manager
# -------------------------
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

@login_manager.user_loader
def load_user(user_id):
    if not user_id:
        return None
    return User.query.get(int(user_id))

# -------------------------
# Helpers
# -------------------------
def to_decimal(v):
    try:
        return decimal.Decimal(str(v))
    except Exception:
        return decimal.Decimal('0.00')

def amount_to_words(amount):
    if num2words is None:
        return str(amount)
    try:
        amt = decimal.Decimal(amount).quantize(decimal.Decimal('0.01'))
        rupees = int(amt)
        paise = int((amt - rupees) * 100)
        words = num2words(rupees, lang='en_IN').capitalize() + " rupees"
        if paise:
            words += " and " + num2words(paise, lang='en_IN') + " paise"
        words += " only"
        return words
    except Exception:
        return str(amount)

# Upload helpers
ALLOWED_EXTENSIONS = {'png','jpg','jpeg','gif','svg'}
def allowed_file(filename):
    return bool(filename) and '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXTENSIONS

def resize_image_file(path, max_w=1200, max_h=400):
    if Image is None:
        return False
    try:
        with Image.open(path) as im:
            im_format = im.format or 'PNG'
            w, h = im.size
            if w <= max_w and h <= max_h:
                return True
            im.thumbnail((max_w, max_h), Image.LANCZOS)
            if im_format.upper() == 'JPEG':
                im.save(path, format='JPEG', quality=85, optimize=True)
            else:
                im.save(path, format=im_format)
        return True
    except Exception as e:
        print("resize_image_file error:", e)
        return False

def save_logo_file(file_storage):
    if not file_storage or file_storage.filename == '' or not allowed_file(file_storage.filename):
        return None
    filename = secure_filename(file_storage.filename)
    timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S%f')
    base, ext = os.path.splitext(filename)
    filename = f"{base}_{timestamp}{ext}"
    upload_dir = os.path.join(app.static_folder, 'uploads')
    os.makedirs(upload_dir, exist_ok=True)
    dest = os.path.join(upload_dir, filename)
    file_storage.save(dest)
    try:
        resize_image_file(dest, max_w=1200, max_h=400)
    except Exception:
        pass
    return filename

def next_invoice_number_for_customer(customer):
    """
    Compute next invoice number for a given Customer model instance.
    Format: {customer.code}-{n}
    """
    prefix = (customer.code or "").strip()
    if not prefix:
        prefix = "INV"

    last = Invoice.query.filter_by(customer_id=customer.id).order_by(Invoice.id.desc()).first()

    if last and last.invoice_number:
        m = re.search(r'-(\d+)$', last.invoice_number)
        if m:
            try:
                next_n = int(m.group(1)) + 1
                return f"{prefix}-{next_n}"
            except Exception:
                pass

    cnt = Invoice.query.filter_by(customer_id=customer.id).count()
    return f"{prefix}-{cnt + 1}"

# -------------------------
# Admin decorator
# -------------------------
def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return login_manager.unauthorized()
        if getattr(current_user, "role", None) != 'admin':
            abort(403)
        return f(*args, **kwargs)
    return decorated

# -------------------------
# Context processors
# -------------------------
@app.context_processor
def inject_global_flags():
    try:
        sample_present = bool(Customer.query.first() or Product.query.first())
    except Exception:
        sample_present = False
    return dict(sample_data_exists=sample_present)

# -------------------------
# Authentication routes
# -------------------------
@app.route('/register', methods=['GET','POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','').strip()
        if not username or not password:
            flash('Username and password required', 'warning')
            return redirect(url_for('register'))
        if User.query.filter_by(username=username).first():
            flash('Username already exists', 'warning')
            return redirect(url_for('register'))
        u = User(username=username)
        u.set_password(password)
        if User.query.count() == 0:
            u.role = 'admin'
        db.session.add(u)
        db.session.commit()
        flash('Registered. Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        password = request.form.get('password','').strip()
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            flash('Logged in successfully.', 'success')
            return redirect(url_for('home'))
        flash('Invalid credentials', 'warning')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('Logged out', 'info')
    return redirect(url_for('login'))

# -------------------------
# Root / Home
# -------------------------
@app.route('/')
def root():
    if current_user.is_authenticated:
        return redirect(url_for('home'))
    return redirect(url_for('login'))

@app.route('/home', endpoint='home')
@login_required
def home():
    """
    Dashboard counts:
    - Admin: sees global counts (same as before)
    - Non-admin:
       - if user has assigned customers -> counts limited to those customers
       - if user has NO assigned customers -> show global counts (fallback)
    """
    # default fallbacks
    total_invoices = 0
    total_customers = 0
    total_users = 0

    try:
        total_users = User.query.count()
    except Exception:
        total_users = 0

    if getattr(current_user, "role", None) == 'admin':
        try:
            total_invoices = Invoice.query.count()
        except Exception:
            total_invoices = 0
        try:
            total_customers = Customer.query.count()
        except Exception:
            total_customers = 0

        return render_template('home.html',
                               total_invoices=total_invoices,
                               total_customers=total_customers,
                               total_users=total_users)

    # Non-admin
    try:
        assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
    except Exception:
        assigned_ids = []

    if assigned_ids:
        try:
            total_customers = len(assigned_ids)
        except Exception:
            total_customers = 0
        try:
            total_invoices = Invoice.query.filter(Invoice.customer_id.in_(assigned_ids)).count()
        except Exception:
            total_invoices = 0
    else:
        try:
            total_customers = Customer.query.count()
        except Exception:
            total_customers = 0
        try:
            total_invoices = Invoice.query.count()
        except Exception:
            total_invoices = 0

    return render_template('home.html',
                           total_invoices=total_invoices,
                           total_customers=total_customers,
                           total_users=total_users)

app.view_functions['home_page'] = app.view_functions['home']

# -------------------------
# Invoice number generator helper
# -------------------------
def generate_invoice_number():
    latest = Invoice.query.order_by(Invoice.id.desc()).first()
    if latest and latest.invoice_number:
        m = re.search(r'(\d+)$', str(latest.invoice_number))
        if m:
            next_num = int(m.group(1)) + 1
            return f"INV-{next_num:05d}"
        else:
            return f"INV-{latest.id + 1:05d}"
    return "INV-00001"

# Alias expected by some templates/snippets
def generate_default_invoice_number():
    return generate_invoice_number()

# -------------------------
# Invoices - list
# -------------------------
from flask_login import current_user
from flask import session
from sqlalchemy import and_
from models import db, Invoice, Customer  # adjust import to your project

@app.route('/invoices', endpoint='index')
@login_required
def invoices_list():
    start = request.args.get('start','').strip()
    end = request.args.get('end','').strip()
    invoice_number = request.args.get('invoice_number','').strip()
    customer_id = request.args.get('customer_id','').strip()
    page = request.args.get('page', 1, type=int)
    per_page = 25

    # access control for non-admin users (same logic you had)
    if getattr(current_user, "role", None) == 'admin':
        assigned_customer_ids = None
    else:
        try:
            assigned_customer_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
        except Exception:
            assigned_customer_ids = None
        if assigned_customer_ids == []:
            assigned_customer_ids = None

    invoices_q = Invoice.query

    # restrict to assigned customers for non-admins
    if assigned_customer_ids is not None:
        invoices_q = invoices_q.filter(Invoice.customer_id.in_(assigned_customer_ids))

    # filter by requested customer (UI)
    if customer_id:
        try:
            cid = int(customer_id)
            if assigned_customer_ids is not None and cid not in assigned_customer_ids:
                # user asked for a customer they shouldn't see -> empty result
                invoices_q = invoices_q.filter(False)
            else:
                invoices_q = invoices_q.filter(Invoice.customer_id == cid)
        except ValueError:
            flash('Invalid customer id', 'warning')
            return redirect(url_for('index'))

    # invoice number partial search (SQLite uses LIKE)
    if invoice_number:
        # safe for SQLite: use lower() comparison (case-insensitive)
        invoices_q = invoices_q.filter(Invoice.invoice_number.ilike(f'%{invoice_number}%'))

    # date filters (inclusive end)
    try:
        if start:
            start_dt = datetime.strptime(start, "%Y-%m-%d")
            invoices_q = invoices_q.filter(Invoice.date >= start_dt)
        if end:
            end_dt = datetime.strptime(end, "%Y-%m-%d")
            # include full day: set to end of day
            end_dt = datetime.combine(end_dt.date(), datetime.max.time())
            invoices_q = invoices_q.filter(Invoice.date <= end_dt)
    except ValueError:
        flash('Date format must be YYYY-MM-DD', 'warning')
        return redirect(url_for('index'))

    invoices_q = invoices_q.order_by(Invoice.date.desc(), Invoice.id.desc())

    # pagination (SQLAlchemy pagination in flask_sqlalchemy)
    try:
        pagination = invoices_q.paginate(page=page, per_page=per_page, error_out=False)
        invoices = pagination.items
    except Exception:
        pagination = None
        invoices = invoices_q.all()

    # customers for dropdown (respect access control)
    try:
        if assigned_customer_ids is None:
            customers = Customer.query.order_by(Customer.name).all()
        else:
            customers = Customer.query.filter(Customer.id.in_(assigned_customer_ids)).order_by(Customer.name).all()
    except Exception:
        customers = []

    cid_val = None
    if customer_id and customer_id.isdigit():
       cid_val = int(customer_id)
    else:
       cid_val = ''

    return render_template(
    'invoice_list.html',
    invoices=invoices,
    pagination=pagination,
    customers=customers,
    filters={
        'invoice_number': invoice_number or '',
        'customer_id': cid_val,
        'start': start or '',
        'end': end or ''
    }
)

# -------------------------
# NEW: Clean invoice_new route (single implementation)
# -------------------------
@app.route('/invoice/new', methods=['GET','POST'], endpoint='new_invoice')
@login_required
def invoice_new():
    if getattr(current_user, "role", None) == 'admin':
        customers = Customer.query.order_by(Customer.name).all()
        default_customer_id = None
    else:
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
        except Exception:
            assigned_ids = []

        if assigned_ids:
            customers = Customer.query.filter(Customer.id.in_(assigned_ids)).order_by(Customer.name).all()
            default_customer_id = customers[0].id if len(customers) == 1 else None
        else:
            customers = Customer.query.order_by(Customer.name).all()
            default_customer_id = None

    products = Product.query.order_by(Product.name).all()

    if request.method == 'GET':
        default_invoice_number = generate_invoice_number()
        return render_template(
            'new_invoice.html',
            customers=customers,
            products=products,
            current_date=datetime.utcnow().date(),
            default_invoice_number=default_invoice_number,
            default_customer_id=default_customer_id
        )

    # POST handling
    cust_id = request.form.get('customer_id', type=int)
    if not cust_id:
        flash("Customer is required.", "danger")
        return redirect(url_for('new_invoice'))

    if getattr(current_user, "role", None) != 'admin' and not current_user.can_access_customer(cust_id):
        flash("You are not allowed to create invoice for that customer.", "danger")
        return redirect(url_for('new_invoice'))

    customer = Customer.query.get(cust_id)
    if not customer:
        flash("Customer not found.", "danger")
        return redirect(url_for('new_invoice'))

    invoice_number = (request.form.get('invoice_number') or '').strip()
    if not invoice_number:
        invoice_number = next_invoice_number_for_customer(customer)

    date_str = request.form.get('invoice_date') or ''
    try:
        if '-' in date_str and date_str.count('-') == 2 and len(date_str.split('-')[2]) == 4:
            inv_date = datetime.strptime(date_str, '%d-%m-%Y')
        else:
            inv_date = datetime.fromisoformat(date_str) if date_str else datetime.utcnow()
    except Exception:
        inv_date = datetime.utcnow()

    tax_percent = to_decimal(request.form.get('tax_percent') or request.form.get('tax') or 0)
    notes = request.form.get('notes', '')

    inv = Invoice(
        invoice_number=invoice_number,
        date=inv_date,
        customer_id=customer.id,
        tax_percent=tax_percent,
        notes=notes,
        created_by=current_user.id
    )
    db.session.add(inv)

    try:
        item_count = int(request.form.get('item-count', 0))
    except Exception:
        item_count = 0

    if item_count == 0:
        max_idx = 0
        for k in request.form.keys():
            m = re.search(r'-(\n\d+)$', k)
            if m:
                idx = int(m.group(1))
                if idx > max_idx:
                    max_idx = idx
        item_count = max_idx

    # -------------------------
    # ITEMS: validate stock and prepare items
    # -------------------------
    # We'll collect item_master adjustments to apply after validation
    stock_adjustments = []  # list of (item_master_obj, qty_to_subtract)

    for i in range(1, item_count + 1):
        # prefer explicit item_id if provided (safer), fallback to item_name / desc
        item_id = request.form.get(f'item_id-{i}', type=int)
        desc = (request.form.get(f'item_name-{i}') or request.form.get(f'desc-{i}') or '').strip()
        if item_id:
            try:
                item_master = ItemMaster.query.get(item_id)
            except Exception:
                item_master = None
            if item_master and not desc:
                desc = item_master.item_name or desc
        else:
            item_master = None

        if not desc:
            continue

        # parse qty safely
        try:
            qty_raw = request.form.get(f'qty-{i}', '0') or '0'
            qty = int(qty_raw)
        except Exception:
            try:
                qty = int(float(request.form.get(f'qty-{i}', '0') or 0))
            except Exception:
                qty = 0

        try:
            price = to_decimal(request.form.get(f'rate-{i}', request.form.get(f'unit_price-{i}', '0')) or 0)
        except Exception:
            price = to_decimal(0)

        if qty <= 0 and price == 0:
            # ignore empty/zero rows
            continue

        # Fallback lookup by name if we don't have a valid item_master
        if not item_master:
            try:
                item_master = ItemMaster.query.filter_by(customer_id=customer.id, item_name=desc).first()
            except Exception:
                item_master = None

        # If we found item_master, enforce stock check
        if item_master:
            try:
                current_stock = int(item_master.item_stock or 0)
            except Exception:
                try:
                    current_stock = int(float(item_master.item_stock or 0))
                except Exception:
                    current_stock = 0

            if qty > current_stock:
                db.session.rollback()
                flash(f"Cannot create invoice: item '{desc}' has only {current_stock} in stock but you requested {qty}.", "danger")
                return redirect(url_for('new_invoice'))

            stock_adjustments.append((item_master, qty))

        # create invoice item record (description uses item_master name if present)
        item_desc_to_save = desc
        if item_master and getattr(item_master, 'item_name', None):
            item_desc_to_save = item_master.item_name

        item = InvoiceItem(description=item_desc_to_save, quantity=qty, unit_price=price)
        try:
            hsn = request.form.get(f'hsn-{i}')
            unit = request.form.get(f'unit-{i}')
            if hsn and hasattr(item, 'hsn'):
                item.hsn = hsn
            if unit and hasattr(item, 'unit'):
                item.unit = unit
        except Exception:
            pass

        inv.items.append(item)

    # At this point all rows validated. Apply stock adjustments.
    try:
        for im, used_qty in stock_adjustments:
            try:
                cur = int(im.item_stock or 0)
            except Exception:
                try:
                    cur = int(float(im.item_stock or 0))
                except Exception:
                    cur = 0
            im.item_stock = cur - int(used_qty)
            if im.item_stock < 0:
                db.session.rollback()
                flash(f"Stock error for item {im.item_name}; would go negative.", "danger")
                return redirect(url_for('new_invoice'))

        db.session.commit()
        flash(f"Invoice created: {inv.invoice_number}", "success")
        return redirect(url_for('invoice_view', invoice_id=inv.id))

    except IntegrityError as e:
        db.session.rollback()
        flash("Invoice number already exists. Try again.", "danger")
        return redirect(url_for('new_invoice'))
    except Exception as e:
        db.session.rollback()
        flash(f"Could not create invoice: {e}", "danger")
        return redirect(url_for('new_invoice'))

# -------------------------
# Invoice VIEW route
# -------------------------
@app.route('/invoice/<int:invoice_id>', endpoint='invoice_view')
@login_required
def invoice_view(invoice_id):
    invoice = Invoice.query.get_or_404(invoice_id)
    return render_template('invoice_view.html', invoice=invoice)

# -------------------------
# Invoice EDIT route
# -------------------------
@app.route('/invoice/<int:invoice_id>/edit', methods=['GET', 'POST'], endpoint='edit_invoice')
@login_required
def edit_invoice(invoice_id):
    invoice = Invoice.query.get_or_404(invoice_id)

    if getattr(current_user, "role", None) != 'admin':
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
        except Exception:
            assigned_ids = []
        if assigned_ids and invoice.customer_id not in assigned_ids:
            flash("You are not allowed to view or edit this invoice.", "danger")
            return redirect(url_for('index'))

    if getattr(current_user, "role", None) == 'admin':
        customers = Customer.query.order_by(Customer.name).all()
    else:
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
        except Exception:
            assigned_ids = []
        if assigned_ids:
            customers = Customer.query.filter(Customer.id.in_(assigned_ids)).order_by(Customer.name).all()
        else:
            customers = Customer.query.order_by(Customer.name).all()

    if request.method == 'GET':
        return render_template('edit_invoice.html', invoice=invoice, customers=customers)

    cust_id = request.form.get('customer_id', type=int)
    if cust_id:
        if current_user.role == 'admin' or current_user.can_access_customer(cust_id):
            invoice.customer_id = cust_id
        else:
            flash('You are not allowed to assign that customer to this invoice.', 'danger')
            return redirect(url_for('edit_invoice', invoice_id=invoice.id))

    tax_percent = request.form.get('tax_percent')
    if tax_percent is not None and tax_percent != '':
        try:
            invoice.tax_percent = to_decimal(tax_percent)
        except Exception:
            flash('Invalid tax percent value; not updated.', 'warning')

    invoice.notes = request.form.get('notes', invoice.notes)

    try:
        db.session.commit()
        flash('Invoice updated.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Could not update invoice: {e}', 'danger')

    return redirect(url_for('invoice_view', invoice_id=invoice.id))

@app.route('/invoice/next_number')
def invoice_next_number():
    cid = request.args.get('customer_id', type=int)
    if not cid:
        return jsonify({"error": "customer_id required"}), 400

    customer = Customer.query.get(cid)
    if not customer:
        return jsonify({"error": "customer not found"}), 404

    next_num = next_invoice_number_for_customer(customer)
    return jsonify({"next_invoice_number": next_num})
# -- CSV export endpoint used by the template's JS --
@app.route('/invoices/export_invoices_csv')
@login_required
def export_invoices_csv():
    ids = request.args.get('ids', '')
    if not ids:
        flash('No invoices selected.', 'warning')
        return redirect(url_for('index'))
    # parse ids safely
    id_list = [int(i) for i in ids.split(',') if i.isdigit()]
    if not id_list:
        flash('No valid invoice ids provided.', 'warning')
        return redirect(url_for('index'))

    invoices = Invoice.query.filter(Invoice.id.in_(id_list)).order_by(Invoice.date).all()

    def generate_csv():
        # header
        yield 'Invoice ID,Invoice Number,Date,Customer,Amount\n'
        for inv in invoices:
            date = inv.date.strftime('%Y-%m-%d') if getattr(inv, 'date', None) else ''
            cust = (inv.customer.name.replace('"','""') if getattr(inv, 'customer', None) and getattr(inv.customer, 'name', None) else '')
            invnum = (inv.invoice_number.replace('"','""') if getattr(inv, 'invoice_number', None) else '')
            amount = getattr(inv, 'total_amount', 0)
            # wrap textual fields in quotes to be safe
            yield f'{inv.id},"{invnum}","{date}","{cust}",{amount}\n'

    return Response(generate_csv(),
                    mimetype='text/csv',
                    headers={'Content-Disposition': 'attachment; filename=invoices_export.csv'})


# -- Print page endpoint used by the template's JS (renders simple print view) --
@app.route('/invoices/print_invoices')
@login_required
def print_invoices():
    ids = request.args.get('ids', '')
    id_list = [int(i) for i in ids.split(',') if i.isdigit()]
    if not id_list:
        flash('No invoices selected for printing.', 'warning')
        return redirect(url_for('index'))
    invoices = Invoice.query.filter(Invoice.id.in_(id_list)).all()
    return render_template('print_invoices.html', invoices=invoices)

# -------------------------
# Customer CRUD
# -------------------------
@app.route('/customers')
@login_required
@admin_required
def customers_list():
    customers = Customer.query.order_by(Customer.name).all()
    return render_template('customers.html', customers=customers)

@app.route('/customers/new', methods=['GET','POST'])
@login_required
@admin_required
def customers_new():
    if request.method == 'POST':
        name = request.form.get('name','').strip()
        address = request.form.get('address','').strip()
        phone = request.form.get('phone','').strip()
        email = request.form.get('email','').strip()
        state = request.form.get('state','').strip()

        if not name:
            flash('Name is required', 'warning')
            return redirect(url_for('customers_new'))

        existing = Customer.query.filter(Customer.name == name).first()
        if existing:
            flash(f"A customer named '{name}' already exists. Please choose a different name or edit the existing customer.", "warning")
            return redirect(url_for('customers_new'))

        logo_file = request.files.get('logo')
        logo_filename = None
        if logo_file:
            try:
                logo_filename = save_logo_file(logo_file)
            except Exception as e:
                flash(f"Logo upload failed: {e}", "warning")

        c = Customer(name=name, address=address, phone=phone, email=email, state=state, logo=logo_filename)
        db.session.add(c)
        try:
            db.session.commit()
            flash('Customer created', 'success')
            return redirect(url_for('customers_list'))
        except IntegrityError:
            db.session.rollback()
            flash('Customer with that name already exists (race condition).', 'danger')
            return redirect(url_for('customers_new'))
        except Exception as e:
            db.session.rollback()
            flash(f'Could not create customer: {e}', 'danger')
            return redirect(url_for('customers_new'))

    return render_template('new_customer.html')

@app.route('/customers/<int:customer_id>/edit', methods=['GET','POST'])
@login_required
@admin_required
def customers_edit(customer_id):
    customer = Customer.query.get_or_404(customer_id)
    if request.method == 'POST':
        code = (request.form.get('code') or '').strip()
        name = request.form.get('name','').strip()
        address = request.form.get('address','').strip()
        phone = request.form.get('phone','').strip()
        email = request.form.get('email','').strip()
        state = request.form.get('state','').strip()

        if not name:
            flash('Name is required', 'warning')
            return redirect(url_for('customers_edit', customer_id=customer_id))

        other = Customer.query.filter(Customer.name == name, Customer.id != customer.id).first()
        if other:
            flash(f"A different customer already uses the name '{name}'. Please choose another name.", "warning")
            return redirect(url_for('customers_edit', customer_id=customer_id))

        logo_file = request.files.get('logo')
        logo_filename = None
        if logo_file:
            try:
                logo_filename = save_logo_file(logo_file)
            except Exception as e:
                flash(f"Logo upload failed: {e}", "warning")

        if logo_filename:
            try:
                if customer.logo:
                    old_path = os.path.join(app.static_folder, 'uploads', customer.logo)
                    if os.path.exists(old_path):
                        os.remove(old_path)
            except Exception:
                pass
            customer.logo = logo_filename

        customer.code = code
        customer.name = name
        customer.address = address
        customer.phone = phone
        customer.email = email
        customer.state = state

        try:
            db.session.commit()
            flash('Customer updated', 'success')
            return redirect(url_for('customers_list'))
        except IntegrityError:
            db.session.rollback()
            flash('Customer with that name already exists (race condition).', 'danger')
            return redirect(url_for('customers_edit', customer_id=customer_id))
        except Exception as e:
            db.session.rollback()
            flash(f'Could not update customer: {e}', 'danger')
            return redirect(url_for('customers_edit', customer_id=customer_id))

    return render_template('customer_form.html', mode='edit', customer=customer)

@app.route('/customers/<int:customer_id>/delete', methods=['POST'])
@login_required
@admin_required
def customers_delete(customer_id):
    customer = Customer.query.get_or_404(customer_id)
    try:
        if customer.logo:
            old_path = os.path.join(app.static_folder, 'uploads', customer.logo)
            if os.path.exists(old_path):
                os.remove(old_path)
    except Exception:
        pass
    db.session.delete(customer)
    db.session.commit()
    flash('Customer deleted', 'success')
    return redirect(url_for('customers_list'))

# Aliases (kept for compatibility)
@app.route('/customers', endpoint='list_customers_admin')
def _list_customers_admin():
    return customers_list()

@app.route('/customers', endpoint='list_customers')
def _list_customers():
    return customers_list()

@app.route('/customers/new', methods=['GET','POST'], endpoint='new_customer')
def _new_customer_alias():
    return customers_new()

@app.route('/customers/<int:cust_id>/edit', methods=['GET','POST'], endpoint='edit_customer')
def _alias_edit_customer(cust_id):
    return customers_edit(customer_id=cust_id)

@app.route('/customers/<int:cust_id>/delete', methods=['POST'], endpoint='delete_customer')
def _alias_delete_customer(cust_id):
    return customers_delete(customer_id=cust_id)

@app.route('/customers/<int:customer_id>')
@login_required
def company_profile(customer_id):
    customer = Customer.query.get_or_404(customer_id)
    return render_template('company_profile.html', customer=customer)

# -------------------------
# Item Master (Products/Items) routes
# -------------------------
@app.route('/items', endpoint='item_list')
@login_required
def items_list():
    from sqlalchemy.orm import joinedload

    if getattr(current_user, "role", None) == 'admin':
        q = ItemMaster.query.options(joinedload(ItemMaster.customer))
    else:
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
        except Exception:
            assigned_ids = []

        if assigned_ids:
            q = ItemMaster.query.filter(ItemMaster.customer_id.in_(assigned_ids)).options(joinedload(ItemMaster.customer))
        else:
            q = ItemMaster.query.options(joinedload(ItemMaster.customer))

    try:
        q = q.join(Customer, ItemMaster.customer).order_by(Customer.name.asc(), ItemMaster.item_code.asc())
    except Exception:
        q = q.order_by(ItemMaster.item_code.asc())

    items = q.all()
    return render_template('items_list.html', items=items)

@app.route('/item/new', methods=['GET', 'POST'])
@login_required
def item_new():
    # Prepare allowed customers for form (admin sees all)
    if getattr(current_user, "role", None) == 'admin':
        customers = Customer.query.order_by(Customer.name).all()
    else:
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c, 'id', None) is not None]
        except Exception:
            assigned_ids = []
        # show only assigned customers if any; otherwise show none to avoid accidental access
        if assigned_ids:
            customers = Customer.query.filter(Customer.id.in_(assigned_ids)).order_by(Customer.name).all()
        else:
            # Option A: show empty list so user cannot select any customer
            customers = []
            # Option B (if you prefer to permit all customers when no mapping exists):
            # customers = Customer.query.order_by(Customer.name).all()

    # POST: process submitted form
    if request.method == 'POST':
        customer_id = request.form.get('customer_id')
        if not customer_id:
            flash("Please select a customer.", "danger")
            return redirect(url_for('item_new'))

        # SERVER-SIDE authorization: use model helper (handles admin case)
        if not current_user.can_access_customer(customer_id):
            flash("You are not authorized to add items for this customer.", "danger")
            return redirect(url_for('item_new'))

        # collect and sanitize inputs
        item_code = (request.form.get('item_code') or '').strip()
        item_name = (request.form.get('item_name') or '').strip()
        item_unit = (request.form.get('item_unit') or '').strip()
        item_stock_raw = request.form.get('item_stock', 0)

        # basic validations
        if not item_code:
            flash("Item code is required.", "danger")
            return redirect(url_for('item_new'))
        if not item_name:
            flash("Item name is required.", "danger")
            return redirect(url_for('item_new'))

        try:
            item_stock = int(item_stock_raw or 0)
            if item_stock < 0:
                raise ValueError
        except Exception:
            flash("Stock must be a non-negative integer.", "danger")
            return redirect(url_for('item_new'))

        # Defensive: ensure customer exists
        customer = Customer.query.get(int(customer_id))
        if not customer:
            flash("Selected customer does not exist.", "danger")
            return redirect(url_for('item_new'))

        # Create and save item
        new_item = ItemMaster(
            customer_id=customer.id,
            item_code=item_code,
            item_name=item_name,
            item_unit=item_unit,
            item_stock=item_stock
        )

        db.session.add(new_item)
        try:
            db.session.commit()
        except IntegrityError as e:
            db.session.rollback()
            # likely duplicate item_code for same customer (uq_customer_itemcode)
            flash("An item with that code already exists for this customer.", "danger")
            return redirect(url_for('item_new'))
        except Exception as e:
            db.session.rollback()
            flash("Unexpected error while saving item.", "danger")
            # optionally log exception here
            return redirect(url_for('item_new'))

        flash("Item added successfully.", "success")
        return redirect(url_for('item_list'))  # replace with your items listing route

    # GET: render form with only allowed customers (no authorization flashes here)
    return render_template('item_new.html', customers=customers)


@app.route('/item/create', methods=['POST'], endpoint='item_create')
@login_required
def item_create():
    customer_id_raw = request.form.get('customer_id')
    item_code = (request.form.get('item_code') or '').strip()
    item_name = (request.form.get('item_name') or '').strip()
    item_unit = (request.form.get('item_unit') or '').strip()
    item_stock_raw = request.form.get('item_stock', '0')

    if not customer_id_raw or not item_code or not item_name:
        flash("Customer, item code and item name are required.", "warning")
        return redirect(url_for('item_new'))

    try:
        customer_id = int(customer_id_raw)
    except Exception:
        flash("Invalid customer selected.", "danger")
        return redirect(url_for('item_new'))

    if getattr(current_user, "role", None) != 'admin':
        allowed = UserCustomerMap.query.filter_by(user_id=current_user.id, customer_id=customer_id).first()
        if not allowed:
            flash("You are not authorized to add items for this customer.", "danger")
            return redirect(url_for('item_new'))

    item_code = item_code.upper()

    try:
        incoming_stock = int(item_stock_raw)
    except Exception:
        try:
            incoming_stock = int(float(item_stock_raw))
        except Exception:
            incoming_stock = 0

    existing_rows = ItemMaster.query.filter_by(customer_id=customer_id, item_code=item_code).all()

    if existing_rows:
        primary = existing_rows[0]
        if item_name:
            primary.item_name = item_name
        if item_unit:
            primary.item_unit = item_unit

        try:
            current_stock = int(primary.item_stock or 0)
        except Exception:
            try:
                current_stock = int(float(primary.item_stock or 0))
            except Exception:
                current_stock = 0

        primary.item_stock = current_stock + incoming_stock

        if len(existing_rows) > 1:
            for dup in existing_rows[1:]:
                try:
                    db.session.delete(dup)
                except Exception:
                    pass

        try:
            db.session.commit()
            flash("Existing item updated (stock adjusted).", "success")
            return redirect(url_for('item_list'))
        except IntegrityError:
            db.session.rollback()
            flash("Could not update item due to a DB constraint error.", "danger")
            return redirect(url_for('item_new'))
        except Exception as e:
            db.session.rollback()
            flash(f"Error updating item: {e}", "danger")
            return redirect(url_for('item_new'))

    item = ItemMaster(
        customer_id=customer_id,
        item_code=item_code,
        item_name=item_name,
        item_unit=item_unit,
        item_stock=incoming_stock
    )
    db.session.add(item)
    try:
        db.session.commit()
        flash("Item saved successfully.", "success")
        return redirect(url_for('item_list'))
    except IntegrityError:
        db.session.rollback()
        flash("Item could not be saved (possible duplicate constraint).", "danger")
        return redirect(url_for('item_new'))
    except Exception as e:
        db.session.rollback()
        flash(f"Error saving item: {e}", "danger")
        return redirect(url_for('item_new'))

@app.route('/item/<int:item_id>/adjust', methods=['GET', 'POST'])
@login_required
def item_adjust(item_id):
    # load item
    item = ItemMaster.query.get_or_404(item_id)

    # authorization guard
    if not current_user.can_access_customer(item.customer_id):
        flash("You are not authorized to adjust this item's stock.", "danger")
        return redirect(url_for('item_list'))

    if request.method == 'POST':
        # parse delta
        try:
            delta = int(request.form.get('delta', 0))
        except Exception:
            flash("Invalid quantity. Enter a number.", "danger")
            return redirect(url_for('item_adjust', item_id=item_id))

        reason = (request.form.get('reason') or '').strip()
        if delta == 0:
            flash("Enter a non-zero quantity to adjust.", "danger")
            return redirect(url_for('item_adjust', item_id=item_id))

        # transactional update
        try:
            # simple update + audit append — avoid explicit session.begin() to prevent nested transaction error
            locked_item = db.session.query(ItemMaster).filter_by(id=item.id).one()
            # with_for_update is a no-op on SQLite; keep it removed for simplicity
            new_stock = int(locked_item.item_stock or 0) + int(delta)
            if new_stock < 0:
                raise ValueError("Resulting stock would be negative.")

            locked_item.item_stock = new_stock

            adj = StockAdjustment(
                item_id=locked_item.id,
                delta=delta,
                reason=reason,
                created_by=current_user.id,
                created_at=datetime.utcnow()
            )
            db.session.add(adj)
            db.session.commit()

            flash(f"Stock updated ({'+' if delta>0 else ''}{delta}).", "success")
            return redirect(url_for('item_list'))


        except ValueError as ve:
            db.session.rollback()
            flash(str(ve), "danger")
            return redirect(url_for('item_adjust', item_id=item_id))
        except SQLAlchemyError as e:
            # DEBUG: print the actual SQLAlchemy exception to server console
            import traceback, sys
            traceback.print_exc(file=sys.stdout)
            db.session.rollback()
            flash(f"Database error while adjusting stock: {str(e)}", "danger")
            return redirect(url_for('item_adjust', item_id=item_id))

        except Exception:
            db.session.rollback()
            flash("Unexpected error while adjusting stock.", "danger")
            return redirect(url_for('item_adjust', item_id=item_id))

    # GET - render form
    return render_template('item_adjust.html', item=item)


@app.route('/item/<int:item_id>/edit', methods=['GET', 'POST'], endpoint='item_edit')
@login_required
def item_edit(item_id):
    # fetch or 404
    item = ItemMaster.query.get_or_404(item_id)

    # authorization: only allow if current_user has access to this item's customer
    if not current_user.can_access_customer(item.customer_id):
        flash("You are not authorized to edit this item.", "danger")
        return redirect(url_for('item_list'))

    if request.method == 'POST':
        # get & validate inputs
        item_code = (request.form.get('item_code') or '').strip()
        item_name = (request.form.get('item_name') or '').strip()
        item_unit = (request.form.get('item_unit') or '').strip()
        item_stock_raw = request.form.get('item_stock', None)

        if not item_code:
            flash("Item code is required.", "danger")
            return redirect(url_for('item_edit', item_id=item_id))
        if not item_name:
            flash("Item name is required.", "danger")
            return redirect(url_for('item_edit', item_id=item_id))

        try:
            if item_stock_raw is not None:
                item_stock = int(item_stock_raw)
                if item_stock < 0:
                    raise ValueError
            else:
                item_stock = item.item_stock or 0
        except Exception:
            flash("Stock must be a non-negative integer.", "danger")
            return redirect(url_for('item_edit', item_id=item_id))

        # apply updates
        item.item_code = item_code
        item.item_name = item_name
        item.item_unit = item_unit
        item.item_stock = item_stock

        try:
            db.session.commit()
            flash("Item updated successfully.", "success")
            return redirect(url_for('item_list'))
   
        except IntegrityError:
            db.session.rollback()
            flash("Could not update item — possible duplicate code for this customer.", "danger")
            return redirect(url_for('item_edit', item_id=item_id))
        except Exception as e:
            db.session.rollback()
            flash(f"Unexpected error while updating item: {e}", "danger")
            return redirect(url_for('item_edit', item_id=item_id))

    # GET: render form pre-filled
    return render_template('item_edit.html', item=item)

# -------------------------
# API endpoints for ItemMaster (used by invoice UI)
# -------------------------
@app.route('/api/customers/<int:customer_id>/items', methods=['GET'])
@login_required
def api_items_for_customer(customer_id):
    if getattr(current_user, "role", None) != 'admin':
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c,'id',None) is not None]
        except Exception:
            assigned_ids = []
        if assigned_ids and customer_id not in assigned_ids:
            return jsonify({"error": "forbidden"}), 403

    items = ItemMaster.query.filter_by(customer_id=customer_id).order_by(ItemMaster.item_name.asc()).all()
    out = []
    for it in items:
        out.append({
            "id": it.id,
            "code": it.item_code,
            "name": it.item_name,
            "unit": it.item_unit,
            "stock": int(it.item_stock or 0)
        })
    return jsonify({"items": out})

@app.route('/api/items/<int:item_id>', methods=['GET'])
@login_required
def api_get_item(item_id):
    it = ItemMaster.query.get_or_404(item_id)
    if getattr(current_user, "role", None) != 'admin':
        try:
            assigned_ids = [int(c.id) for c in getattr(current_user, 'customers', []) if c and getattr(c,'id',None) is not None]
        except Exception:
            assigned_ids = []
        if assigned_ids and it.customer_id not in assigned_ids:
            return jsonify({"error": "forbidden"}), 403

    return jsonify({
        "id": it.id,
        "code": it.item_code,
        "name": it.item_name,
        "unit": it.item_unit,
        "stock": int(it.item_stock or 0)
    })

# -------------------------
# User management (admin)
# -------------------------
@app.route('/users')
@login_required
@admin_required
def users_list():
    users = User.query.order_by(User.id.desc()).all()
    return render_template('users.html', users=users)

@app.route('/users/new', methods=['GET', 'POST'])
@login_required
@admin_required
def users_new():
    customers = Customer.query.order_by(Customer.name).all()

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()
        role = request.form.get('role', 'user').strip()

        if not username or not password:
            flash('Username and password required', 'danger')
            return redirect(url_for('users_new'))

        if User.query.filter_by(username=username).first():
            flash('Username already exists', 'danger')
            return redirect(url_for('users_new'))

        new_user = User(username=username, role=role)
        new_user.set_password(password)

        try:
            selected_ids = [int(x) for x in request.form.getlist('customers') if x]
        except Exception:
            selected_ids = []

        if selected_ids:
            selected_objs = Customer.query.filter(Customer.id.in_(selected_ids)).all()
            new_user.customers = selected_objs

        try:
            db.session.add(new_user)
            db.session.commit()
            flash('User created', 'success')
            return redirect(url_for('users_list'))
        except Exception as e:
            db.session.rollback()
            flash(f'Could not create user: {e}', 'danger')
            return redirect(url_for('users_new'))

    return render_template("users/new.html", customers=customers)

@app.route('/users/<int:user_id>/edit', methods=['GET','POST'])
@login_required
@admin_required
def users_edit(user_id):
    user = User.query.get_or_404(user_id)
    customers = Customer.query.order_by(Customer.name).all()
    if request.method == 'POST':
        username = request.form.get('username','').strip()
        role = request.form.get('role','user').strip()
        password = request.form.get('password','').strip()
        selected_customer_ids = request.form.getlist('customers')

        if not username:
            flash('Username is required', 'warning')
            return redirect(url_for('users_edit', user_id=user_id))

        other = User.query.filter(User.username == username, User.id != user.id).first()
        if other:
            flash('Username already taken', 'warning')
            return redirect(url_for('users_edit', user_id=user_id))

        user.username = username
        user.role = role
        if password:
            user.set_password(password)

        try:
            ids = []
            try:
                ids = [int(x) for x in selected_customer_ids if x != '']
            except Exception:
                ids = []
            if ids:
                selected_objs = Customer.query.filter(Customer.id.in_(ids)).all()
                user.customers[:] = selected_objs
            else:
                user.customers[:] = []
            db.session.commit()
            flash('User updated successfully.', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Could not update user: {e}', 'danger')
        return redirect(url_for('users_list'))

    assigned_ids = [c.id for c in user.customers]
    return render_template('users/edit_user.html', user=user, customers=customers, assigned_ids=assigned_ids)

@app.route('/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def users_delete(user_id):
    if current_user.id == user_id:
        flash("You can't delete your own account.", "warning")
        return redirect(url_for('users_list'))
    u = User.query.get_or_404(user_id)
    try:
        db.session.delete(u)
        db.session.commit()
        flash(f'User {u.username} deleted.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Could not delete user: {e}', 'danger')
    return redirect(url_for('users_list'))

# Aliases (kept)
@app.route('/users', endpoint='list_users')
def _alias_list_users():
    return users_list()

@app.route('/users/new', methods=['GET','POST'], endpoint='new_user')
def _alias_new_user():
    return users_new()

@app.route('/users/new', methods=['GET','POST'], endpoint='create_user')
def _alias_create_user():
    return users_new()

@app.route('/users/<int:user_id>/delete', methods=['POST'], endpoint='delete_user')
def _alias_delete_user(user_id):
    return users_delete(user_id)

# -------------------------
# Utility / small routes
# -------------------------
@app.route('/add-sample-data')
def add_sample_data():
    created = []
    try:
        if Customer.query.count() == 0:
            c1 = Customer(name='ACME Corp', address='Street 1', phone='1111111111', email='acme@example.com')
            c2 = Customer(name='Beta LLC', address='Road 2', phone='2222222222', email='beta@example.com')
            db.session.add_all([c1, c2])
            created.append('customers')
        if Product.query.count() == 0:
            p1 = Product(code='P001', name='Widget A', price=Decimal('199.00'))
            p2 = Product(code='P002', name='Widget B', price=Decimal('349.00'))
            db.session.add_all([p1, p2])
            created.append('products')
        if created:
            db.session.commit()
            flash(f"Sample data added: {', '.join(created)}", "success")
        else:
            flash("Sample data already exists.", "info")
    except Exception as e:
        db.session.rollback()
        flash(f"Could not add sample data: {e}", "danger")
    return redirect(url_for('index'))

@app.route('/init-db')
def init_db():
    try:
        with app.app_context():
            db.create_all()
        flash("Database tables created/ensured.", "success")
    except Exception as e:
        flash(f"Could not init DB: {e}", "danger")
    return redirect(url_for('index'))

# -------------------------
# Utility: create default admin if none
# -------------------------
def create_default_admin():
    if User.query.count() == 0:
        admin = User(username='admin')
        admin.set_password('admin123')
        admin.role = 'admin'
        db.session.add(admin)
        db.session.commit()
        print("Created default admin -> username: admin password: admin123")

# DEBUG: list registered endpoints and routes (temporary — remove after use)
print("\n--- Flask URL map ---")
for r in app.url_map.iter_rules():
    print(f"endpoint: {r.endpoint:30}  rule: {r.rule:30}  methods: {sorted(r.methods)}")
print("--- end url map ---\n")

# -----------------
# Run
# -------------------------
if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        try:
            create_default_admin()
        except Exception:
            pass

        print("Registered routes:")
        for r in app.url_map.iter_rules():
            print(r.endpoint, r)

    app.run(debug=True)
