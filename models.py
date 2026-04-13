# models.py
from datetime import datetime
from decimal import Decimal, InvalidOperation
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()

# -------------------------
# Association table (many-to-many) User <-> Customer
# kept for relationship convenience in User.customers / Customer.users
# -------------------------
user_customers = db.Table(
    'user_customers',
    db.Column('user_id', db.Integer, db.ForeignKey('user.id'), primary_key=True),
    db.Column('customer_id', db.Integer, db.ForeignKey('customer.id'), primary_key=True)
)


def to_decimal(v):
    """
    Normalize a value to Decimal safely.
    Accepts numbers, strings or Decimal; always returns a Decimal quantized to 2 dp when used.
    """
    if v is None:
        return Decimal('0.00')
    try:
        # str() helps with floats and Decimal inputs
        return Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0.00')


# -------------------------
# User model
# -------------------------
class User(db.Model, UserMixin):
    __tablename__ = 'user'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='user')

    # Many-to-many relationship to customers (uses user_customers association table)
    customers = db.relationship(
        'Customer',
        secondary=user_customers,
        back_populates='users',
        lazy='select'
    )

    def __repr__(self):
        return f"<User id={self.id} username={self.username} role={self.role}>"

    def set_password(self, password):
        """Set password hash. Do nothing for empty/None password."""
        if not password:
            return
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Return False if no hash present or if password missing."""
        if not self.password_hash or not password:
            return False
        return check_password_hash(self.password_hash, password)

    def can_access_customer(self, customer_id):
        """
        Admin can access all; otherwise check the user's assigned customers.
        Returns True/False.
        """
        if self.role == 'admin':
            return True
        try:
            cid = int(customer_id)
        except Exception:
            return False
        return any(c.id == cid for c in self.customers)


# -------------------------
# Explicit mapping table model (optional convenience)
# -------------------------
class UserCustomerMap(db.Model):
    __tablename__ = 'user_customer_map'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id', ondelete='CASCADE'), nullable=False)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'customer_id', name='uq_user_customer_map'),
    )

    def __repr__(self):
        return f"<UserCustomerMap id={self.id} user_id={self.user_id} customer_id={self.customer_id}>"


# -------------------------
# Customer model
# -------------------------
class Customer(db.Model):
    __tablename__ = 'customer'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False, unique=True)
    address = db.Column(db.String(400))
    phone = db.Column(db.String(80))
    email = db.Column(db.String(120))
    state = db.Column(db.String(120))
    logo = db.Column(db.String(300))
    code = db.Column(db.String(80), unique=True, nullable=False)

    # back-populate users relationship (many-to-many)
    users = db.relationship(
        'User',
        secondary=user_customers,
        back_populates='customers',
        lazy='select'
    )

    invoices = db.relationship('Invoice', back_populates='customer', cascade='all, delete-orphan')
    # items relationship: ItemMaster entries for this customer
    items = db.relationship('ItemMaster', back_populates='customer', cascade='all, delete-orphan')

    __table_args__ = (
        db.Index('ix_customer_code', 'code'),
    )

    def __repr__(self):
        return f"<Customer id={self.id} name={self.name}>"


# -------------------------
# Product (legacy / generic product table)
# -------------------------
class Product(db.Model):
    __tablename__ = 'product'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=True)
    name = db.Column(db.String(200), nullable=False)
    price = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal('0.00'))

    def __repr__(self):
        return f"<Product id={self.id} code={self.code} name={self.name}>"


# -------------------------
# ItemMaster - per-customer item master
# -------------------------
class ItemMaster(db.Model):
    __tablename__ = 'item_master'
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id', ondelete='CASCADE'), nullable=False)
    item_code = db.Column(db.String(100), nullable=False)
    item_name = db.Column(db.String(255), nullable=False)
    item_unit = db.Column(db.String(50), nullable=True)
    item_stock = db.Column(db.Integer, nullable=False, default=0)

    customer = db.relationship('Customer', back_populates='items')

    __table_args__ = (
        db.UniqueConstraint('customer_id', 'item_code', name='uq_customer_itemcode'),
    )

    def __repr__(self):
        return f"<ItemMaster id={self.id} customer_id={self.customer_id} code={self.item_code} name={self.item_name}>"


# -------------------------
# Invoice and InvoiceItem
# -------------------------
class Invoice(db.Model):
    __tablename__ = 'invoice'
    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(64), nullable=False, unique=True)
    date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    # If a customer is removed, cascade invoices too (keeps DB consistent)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id', ondelete='CASCADE'), nullable=False)
    tax_percent = db.Column(db.Numeric(5, 2), default=Decimal('0.00'))
    notes = db.Column(db.Text, nullable=True)
    # created_by set null on delete of user (keep invoice record)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='SET NULL'), nullable=True)

    customer = db.relationship('Customer', back_populates='invoices')
    items = db.relationship('InvoiceItem', back_populates='invoice', cascade='all, delete-orphan')
    creator = db.relationship('User', backref='created_invoices', foreign_keys=[created_by])

    __table_args__ = (
        db.Index('ix_invoice_number', 'invoice_number'),
    )

    def __repr__(self):
        return f"<Invoice id={self.id} number={self.invoice_number} customer_id={self.customer_id}>"

    @property
    def subtotal(self):
        """
        Sum of line totals (quantity * unit_price). Returns Decimal quantized to 2 decimal places.
        """
        try:
            s = sum((to_decimal(item.quantity) * to_decimal(item.unit_price)) for item in self.items)
            return to_decimal(s).quantize(Decimal('0.01'))
        except Exception:
            return Decimal('0.00')

    @property
    def tax_amount(self):
        """
        Compute tax based on subtotal and tax_percent.
        """
        try:
            if self.tax_percent:
                tax = (self.subtotal * to_decimal(self.tax_percent) / Decimal('100')).quantize(Decimal('0.01'))
                return tax
            return Decimal('0.00')
        except Exception:
            return Decimal('0.00')

    @property
    def total_amount(self):
        """
        subtotal + tax_amount, quantized to 2 dp.
        """
        try:
            total = self.subtotal + self.tax_amount
            return to_decimal(total).quantize(Decimal('0.01'))
        except Exception:
            return Decimal('0.00')


class InvoiceItem(db.Model):
    __tablename__ = 'invoice_item'
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.id'), nullable=False)
    description = db.Column(db.String(512), nullable=False)
    quantity = db.Column(db.Integer, nullable=False, default=1)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal('0.00'))

    invoice = db.relationship('Invoice', back_populates='items')

    def __repr__(self):
        return f"<InvoiceItem id={self.id} invoice_id={self.invoice_id} qty={self.quantity}>"

    @property
    def line_total(self):
        try:
            return (to_decimal(self.quantity) * to_decimal(self.unit_price)).quantize(Decimal('0.01'))
        except Exception:
            return Decimal('0.00')


# -------------------------
# StockAdjustment model
# -------------------------
class StockAdjustment(db.Model):
    __tablename__ = 'stock_adjustment'
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey('item_master.id', ondelete='CASCADE'), nullable=False)
    delta = db.Column(db.Integer, nullable=False)          # +ve or -ve
    reason = db.Column(db.String(400))
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    item = db.relationship('ItemMaster', backref='adjustments')
    user = db.relationship('User', backref='stock_adjustments')

    def __repr__(self):
        return f"<StockAdjustment id={self.id} item_id={self.item_id} delta={self.delta} by={self.created_by}>"
