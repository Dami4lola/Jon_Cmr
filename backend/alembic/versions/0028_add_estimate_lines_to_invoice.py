"""Give invoices the estimate's charge lines

Invoices now print in the same Full, Customer and Detailed copies as estimates, so they
carry the estimate's extra charge lines: scaffolding, tooling, heavy equipment, rental,
fuel, permit and engineering, typed in by the manager and added to the subtotal.

redseal_amount is the Red Seal share of labour_amount, filled from the timesheets. It is
already inside labour_amount and is never added to the subtotal again; the PDF uses it
to split the labour line.

Every column defaults to 0, which is exactly what every existing invoice billed, so no
backfill is needed and old invoices reprint with the same totals.

Revision ID: 0028
Revises: 0027
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect as sa_inspect

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None

NEW_AMOUNT_COLUMNS = [
    "scaffolding_amount",
    "tooling_amount",
    "heavy_equipment_amount",
    "rental_amount",
    "fuel_amount",
    "permits_fee",
    "engineering_fee",
    "redseal_amount",
]


def upgrade() -> None:
    inspector = sa_inspect(op.get_bind())
    if "invoice" not in inspector.get_table_names():
        return

    existing_columns = {column["name"] for column in inspector.get_columns("invoice")}
    for name in NEW_AMOUNT_COLUMNS:
        if name not in existing_columns:
            op.add_column(
                "invoice",
                sa.Column(name, sa.Numeric(precision=10, scale=2), nullable=False, server_default="0"),
            )


def downgrade() -> None:
    for name in reversed(NEW_AMOUNT_COLUMNS):
        op.drop_column("invoice", name)
