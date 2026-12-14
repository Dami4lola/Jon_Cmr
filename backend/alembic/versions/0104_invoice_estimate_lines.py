"""Give invoices the estimate's charge lines, behind the invoice_templates feature

Invoices can print in the same Full, Customer and Detailed copies as estimates and carry
the estimate's extra charge lines: scaffolding, tooling, heavy equipment, rental, fuel,
permit and engineering, typed in by the manager and added to the subtotal.

redseal_amount is the Red Seal share of labour_amount, filled from the timesheets. It is
already inside labour_amount and is never added to the subtotal again.

Every column defaults to 0, which is what every existing invoice billed, so old invoices
keep their totals. invoice already has row-level security, so no policy changes.

The invoice_templates feature is in no plan. A company gets it through a
company_feature_override row; Just Jon's is added with his data import.

Revision ID: 0104_invoice_estimate_lines
Revises: 0103_same_company_links
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '0104_invoice_estimate_lines'
down_revision: Union[str, None] = '0103_same_company_links'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_AMOUNT_COLUMNS = [
    'scaffolding_amount',
    'tooling_amount',
    'heavy_equipment_amount',
    'rental_amount',
    'fuel_amount',
    'permits_fee',
    'engineering_fee',
    'redseal_amount',
]


def upgrade() -> None:
    with op.batch_alter_table('invoice') as batch:
        for name in NEW_AMOUNT_COLUMNS:
            batch.add_column(sa.Column(name, sa.Numeric(precision=10, scale=2), nullable=False, server_default='0'))
    op.execute(
        "INSERT INTO feature (code, name) VALUES ('invoice_templates', 'Invoice copies and estimate charge lines')"
    )


def downgrade() -> None:
    op.execute(
        "DELETE FROM company_feature_override WHERE feature_id = "
        "(SELECT id FROM feature WHERE code = 'invoice_templates')"
    )
    op.execute("DELETE FROM feature WHERE code = 'invoice_templates'")
    with op.batch_alter_table('invoice') as batch:
        for name in reversed(NEW_AMOUNT_COLUMNS):
            batch.drop_column(name)
