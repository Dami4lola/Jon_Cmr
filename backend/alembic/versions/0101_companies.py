"""companies, and company_id on every company-owned table

Run on an empty database: company_id is NOT NULL with no default, so the company
tables must have no rows yet. Just Jon's rows arrive afterwards through
scripts/import_legacy.py, already carrying their company_id.

job_worker_link and user_role_link stay without company_id. They only pair two ids;
the job, worker and user on either side are company-owned, and the app inserts the
links through relationships, which cannot stamp an extra column.

Revision ID: 0101_companies
Revises: 0100_baseline
Create Date: 2026-12-05 22:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


revision: str = '0101_companies'
down_revision: Union[str, None] = '0100_baseline'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMPANY_TABLES = [
    'client', 'estimate', 'estimate_equipment_row', 'estimate_material_row',
    'estimate_scaffolding_row', 'estimate_task', 'estimate_tooling_row',
    'inspection_photo', 'invoice', 'job', 'job_inspection', 'job_photo',
    'job_worker_schedule', 'purchase_list_item', 'receipt', 'sms_log',
    'time_off_request', 'timesheet', 'timesheet_inventory_item', 'user', 'worker',
]


def upgrade() -> None:
    op.create_table('company',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('slug', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('legal_name', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('office_address', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('phone', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('email', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('hst_number', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('logo_s3_key', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('hst_rate', sa.Numeric(precision=5, scale=4), nullable=False),
    sa.Column('labour_rate', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('redseal_rate', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('billable_km_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('km_rate_own_vehicle', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('minimum_hours', sa.Numeric(precision=4, scale=2), nullable=False),
    sa.Column('company_card_digits', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_company_slug'), 'company', ['slug'], unique=True)

    for table in COMPANY_TABLES:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column('company_id', sa.Integer(), nullable=False))
            batch.create_index(f'ix_{table}_company_id', ['company_id'], unique=False)
            batch.create_foreign_key(f'fk_{table}_company_id', 'company', ['company_id'], ['id'])

    with op.batch_alter_table('user') as batch:
        batch.add_column(sa.Column('is_platform_admin', sa.Boolean(), nullable=False))

    # Invoice and estimate numbers now count separately for each company.
    with op.batch_alter_table('invoice') as batch:
        batch.drop_index('ix_invoice_invoice_number')
        batch.create_index('ix_invoice_invoice_number', ['invoice_number'], unique=False)
        batch.create_unique_constraint('uq_invoice_company_number', ['company_id', 'invoice_number'])
    with op.batch_alter_table('estimate') as batch:
        batch.drop_index('ix_estimate_estimate_number')
        batch.create_index('ix_estimate_estimate_number', ['estimate_number'], unique=False)
        batch.create_unique_constraint('uq_estimate_company_number', ['company_id', 'estimate_number'])

    # Settings are keyed by (company_id, key) now; the table starts empty.
    op.drop_table('app_settings')
    op.create_table('app_settings',
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('key', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('value', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['company.id'], ),
    sa.PrimaryKeyConstraint('company_id', 'key')
    )


def downgrade() -> None:
    op.drop_table('app_settings')
    op.create_table('app_settings',
    sa.Column('key', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('value', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    with op.batch_alter_table('estimate') as batch:
        batch.drop_constraint('uq_estimate_company_number', type_='unique')
        batch.drop_index('ix_estimate_estimate_number')
        batch.create_index('ix_estimate_estimate_number', ['estimate_number'], unique=True)
    with op.batch_alter_table('invoice') as batch:
        batch.drop_constraint('uq_invoice_company_number', type_='unique')
        batch.drop_index('ix_invoice_invoice_number')
        batch.create_index('ix_invoice_invoice_number', ['invoice_number'], unique=True)
    with op.batch_alter_table('user') as batch:
        batch.drop_column('is_platform_admin')
    for table in reversed(COMPANY_TABLES):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f'fk_{table}_company_id', type_='foreignkey')
            batch.drop_index(f'ix_{table}_company_id')
            batch.drop_column('company_id')
    op.drop_index(op.f('ix_company_slug'), table_name='company')
    op.drop_table('company')
