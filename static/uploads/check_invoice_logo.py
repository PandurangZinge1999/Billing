# check_invoice_logo.py
from app import app, Invoice
with app.app_context():
    invoice_id = 7   # change if you are testing a different invoice id
    inv = Invoice.query.get(invoice_id)
    if not inv:
        print("Invoice not found:", invoice_id)
    else:
        print("Invoice id:", inv.id)
        cust = inv.customer
        if not cust:
            print("Invoice has no customer linked.")
        else:
            print("Customer id:", cust.id)
            print("Customer name:", cust.name)
            print("customer.logo repr:", repr(cust.logo))
