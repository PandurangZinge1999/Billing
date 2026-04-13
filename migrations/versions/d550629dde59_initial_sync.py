"""initial sync

Revision ID: d550629dde59
Revises: f0cecb9a7e18
Create Date: 2025-11-28 16:13:40.890497

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd550629dde59'
down_revision = 'f0cecb9a7e18'
branch_labels = None
depends_on = None


def upgrade():
    # minimal safe changes for SQLite: only create indexes (no table rebuilds)
    conn = op.get_bind()
    dialect = conn.dialect.name

    # create index on invoice.invoice_number if not exists
    try:
        op.create_index('ix_invoice_invoice_number', 'invoice', ['invoice_number'])
    except Exception:
        # ignore if already exists or DB doesn't support
        pass

    # create index on customer.code if not exists
    try:
        op.create_index('ix_customer_code', 'customer', ['code'])
    except Exception:
        pass


    # ### end Alembic commands ###

def downgrade():
    # drop the indexes if present (best-effort)
    try:
        op.drop_index('ix_invoice_invoice_number', table_name='invoice')
    except Exception:
        pass

    try:
        op.drop_index('ix_customer_code', table_name='customer')
    except Exception:
        pass


    # ### end Alembic commands ###
