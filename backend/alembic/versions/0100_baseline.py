"""baseline schema for the multi-company database

The new database starts from this one revision; the history before it is in
alembic/legacy for reference and is not loaded. Just Jon's data arrives through
scripts/import_legacy.py, not through migrations.

Revision ID: 0100_baseline
Revises: 
Create Date: 2026-12-05 20:48:26.427253

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = '0100_baseline'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('app_settings',
    sa.Column('key', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('value', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    op.create_table('client',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('phone_number', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('email', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('address', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_client_name'), 'client', ['name'], unique=False)
    op.create_table('material_price_cache',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('query', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('product_name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('price', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('price_value', sa.Float(), nullable=True),
    sa.Column('thumbnail', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('product_url', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('source', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('fetched_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_material_price_cache_fetched_at'), 'material_price_cache', ['fetched_at'], unique=False)
    op.create_index(op.f('ix_material_price_cache_query'), 'material_price_cache', ['query'], unique=False)
    op.create_table('role',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_role_name'), 'role', ['name'], unique=True)
    op.create_table('user',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('username', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('email', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('hashed_password', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_user_email'), 'user', ['email'], unique=True)
    op.create_index(op.f('ix_user_username'), 'user', ['username'], unique=True)
    op.create_table('job',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('client_id', sa.Integer(), nullable=False),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('details', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('start_date', sa.Date(), nullable=True),
    sa.Column('end_date', sa.Date(), nullable=True),
    sa.Column('scheduled_time', sa.Time(), nullable=True),
    sa.Column('estimated_duration', sa.Numeric(precision=4, scale=2), nullable=True),
    sa.Column('is_completed', sa.Boolean(), nullable=False),
    sa.Column('estimate_amount', sa.Numeric(precision=10, scale=2), nullable=True),
    sa.Column('is_redseal_trade', sa.Boolean(), nullable=False),
    sa.Column('billable_labour_rate', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('billable_redseal_rate', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('billable_km_rate', sa.Numeric(precision=5, scale=2), nullable=True),
    sa.Column('calculated_distance_km', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('address_override', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.ForeignKeyConstraint(['client_id'], ['client.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_job_client_id'), 'job', ['client_id'], unique=False)
    op.create_index(op.f('ix_job_is_completed'), 'job', ['is_completed'], unique=False)
    op.create_index(op.f('ix_job_start_date'), 'job', ['start_date'], unique=False)
    op.create_table('purchase_list_item',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('quantity', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('priority', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('notes', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('added_by_id', sa.Integer(), nullable=True),
    sa.Column('added_at', sa.DateTime(), nullable=False),
    sa.Column('purchased_by_id', sa.Integer(), nullable=True),
    sa.Column('purchased_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['added_by_id'], ['user.id'], ),
    sa.ForeignKeyConstraint(['purchased_by_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_purchase_list_item_status'), 'purchase_list_item', ['status'], unique=False)
    op.create_table('user_role_link',
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('role_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['role_id'], ['role.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('user_id', 'role_id')
    )
    op.create_table('worker',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('hourly_rate', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('charges_hst', sa.Boolean(), nullable=False),
    sa.Column('is_employee', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id')
    )
    op.create_table('estimate',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=True),
    sa.Column('client_id', sa.Integer(), nullable=True),
    sa.Column('client_name_override', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('address_override', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('estimate_number', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_date', sa.Date(), nullable=False),
    sa.Column('scope_of_work', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('notes', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('crew_size', sa.Integer(), nullable=False),
    sa.Column('techs_traveling', sa.Integer(), nullable=False),
    sa.Column('distance_km', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('km_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('redseal_techs', sa.Integer(), nullable=False),
    sa.Column('redseal_rate', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('dump_fee', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('permits_fee', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('engineering_fee', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('admin_fee', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('heavy_equipment_rate', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('include_admin_fee', sa.Boolean(), nullable=False),
    sa.Column('include_hst', sa.Boolean(), nullable=False),
    sa.Column('total_hours', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('travel_days', sa.Integer(), nullable=False),
    sa.Column('labour_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('redseal_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('travel_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('materials_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('heavy_equipment_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('rental_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('fuel_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('scaffolding_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('tooling_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('admin_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('subtotal', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('hst_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.ForeignKeyConstraint(['client_id'], ['client.id'], ),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_estimate_client_id'), 'estimate', ['client_id'], unique=False)
    op.create_index(op.f('ix_estimate_estimate_number'), 'estimate', ['estimate_number'], unique=True)
    op.create_index(op.f('ix_estimate_job_id'), 'estimate', ['job_id'], unique=True)
    op.create_table('invoice',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('invoice_number', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_date', sa.Date(), nullable=False),
    sa.Column('due_date', sa.Date(), nullable=True),
    sa.Column('period_start', sa.Date(), nullable=True),
    sa.Column('period_end', sa.Date(), nullable=True),
    sa.Column('subtotal', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('hst_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('total', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('labour_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('travel_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('materials_amount', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('inventory_materials', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('dump_fee', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('admin_fee', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('total_labour_hours', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('total_distance_km', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('km_rate', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('labour_rate', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('redseal_rate', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('scope_of_work', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('notes', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_invoice_invoice_number'), 'invoice', ['invoice_number'], unique=True)
    op.create_index(op.f('ix_invoice_job_id'), 'invoice', ['job_id'], unique=False)
    op.create_table('job_inspection',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('type', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('customer_name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('is_company_truck_required', sa.Boolean(), nullable=False),
    sa.Column('materials_needed', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('special_tools_needed', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('existing_damage_notes', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('flooring_protection_needed', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('dump_run_required', sa.Boolean(), nullable=True),
    sa.Column('customer_keeping_materials', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('materials_to_return', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('inventory_used', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('pickup_required', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('damages_or_quality_concerns', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('scope_change_notes', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_job_inspection_job_id'), 'job_inspection', ['job_id'], unique=False)
    op.create_table('job_photo',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('public_url', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('content_type', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('caption', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('uploaded_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_job_photo_job_id'), 'job_photo', ['job_id'], unique=False)
    op.create_table('job_worker_link',
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('worker_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.ForeignKeyConstraint(['worker_id'], ['worker.id'], ),
    sa.PrimaryKeyConstraint('job_id', 'worker_id')
    )
    op.create_table('job_worker_schedule',
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('worker_id', sa.Integer(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.ForeignKeyConstraint(['worker_id'], ['worker.id'], ),
    sa.PrimaryKeyConstraint('job_id', 'worker_id', 'date')
    )
    op.create_table('sms_log',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('client_id', sa.Integer(), nullable=False),
    sa.Column('phone_number', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('message_body', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('twilio_sid', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('error_message', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('sent_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['client_id'], ['client.id'], ),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_sms_log_job_id'), 'sms_log', ['job_id'], unique=False)
    op.create_table('time_off_request',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('worker_id', sa.Integer(), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('dates', sa.JSON(), nullable=False),
    sa.Column('reason', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('manager_note', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('reviewed_by_id', sa.Integer(), nullable=True),
    sa.Column('reviewed_at', sa.DateTime(), nullable=True),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['reviewed_by_id'], ['user.id'], ),
    sa.ForeignKeyConstraint(['worker_id'], ['worker.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_time_off_request_status'), 'time_off_request', ['status'], unique=False)
    op.create_index(op.f('ix_time_off_request_worker_id'), 'time_off_request', ['worker_id'], unique=False)
    op.create_table('timesheet',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('worker_id', sa.Integer(), nullable=True),
    sa.Column('worker_name_snapshot', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('job_id', sa.Integer(), nullable=False),
    sa.Column('date', sa.Date(), nullable=False),
    sa.Column('hours_worked', sa.Numeric(precision=4, scale=2), nullable=False),
    sa.Column('break_duration', sa.Numeric(precision=4, scale=2), nullable=False),
    sa.Column('used_company_truck', sa.Boolean(), nullable=False),
    sa.Column('worked_at_hq', sa.Boolean(), nullable=False),
    sa.Column('is_redseal', sa.Boolean(), nullable=False),
    sa.Column('notes', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('company_materials', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('personal_materials', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('minimum_hours_override', sa.Numeric(precision=4, scale=2), nullable=True),
    sa.Column('calculated_pay', sa.Numeric(precision=10, scale=2), nullable=True),
    sa.Column('is_paid', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['job_id'], ['job.id'], ),
    sa.ForeignKeyConstraint(['worker_id'], ['worker.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_timesheet_date'), 'timesheet', ['date'], unique=False)
    op.create_index(op.f('ix_timesheet_is_paid'), 'timesheet', ['is_paid'], unique=False)
    op.create_index(op.f('ix_timesheet_job_id'), 'timesheet', ['job_id'], unique=False)
    op.create_index(op.f('ix_timesheet_worker_id'), 'timesheet', ['worker_id'], unique=False)
    op.create_table('estimate_equipment_row',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('estimate_id', sa.Integer(), nullable=False),
    sa.Column('category', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('rate', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('unit', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('markup_pct', sa.Numeric(precision=5, scale=2), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['estimate_id'], ['estimate.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_estimate_equipment_row_estimate_id'), 'estimate_equipment_row', ['estimate_id'], unique=False)
    op.create_table('estimate_material_row',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('estimate_id', sa.Integer(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('unit_cost', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['estimate_id'], ['estimate.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_estimate_material_row_estimate_id'), 'estimate_material_row', ['estimate_id'], unique=False)
    op.create_table('estimate_scaffolding_row',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('estimate_id', sa.Integer(), nullable=False),
    sa.Column('component', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('rate_per_day', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['estimate_id'], ['estimate.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_estimate_scaffolding_row_estimate_id'), 'estimate_scaffolding_row', ['estimate_id'], unique=False)
    op.create_table('estimate_task',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('estimate_id', sa.Integer(), nullable=False),
    sa.Column('phase', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('hours', sa.Numeric(precision=6, scale=2), nullable=False),
    sa.Column('uses_heavy_equipment', sa.Boolean(), nullable=False),
    sa.Column('uses_redseal', sa.Boolean(), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['estimate_id'], ['estimate.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_estimate_task_estimate_id'), 'estimate_task', ['estimate_id'], unique=False)
    op.create_table('estimate_tooling_row',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('estimate_id', sa.Integer(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('quantity', sa.Numeric(precision=8, scale=2), nullable=False),
    sa.Column('unit_cost', sa.Numeric(precision=10, scale=2), nullable=False),
    sa.Column('sort_order', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['estimate_id'], ['estimate.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_estimate_tooling_row_estimate_id'), 'estimate_tooling_row', ['estimate_id'], unique=False)
    op.create_table('inspection_photo',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('inspection_id', sa.Integer(), nullable=False),
    sa.Column('public_url', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('caption', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('uploaded_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['inspection_id'], ['job_inspection.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_inspection_photo_inspection_id'), 'inspection_photo', ['inspection_id'], unique=False)
    op.create_table('receipt',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('timesheet_id', sa.Integer(), nullable=False),
    sa.Column('public_url', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('content_type', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('amount', sa.Numeric(precision=8, scale=2), nullable=True),
    sa.Column('amount_after_tax', sa.Numeric(precision=8, scale=2), nullable=True),
    sa.Column('uploaded_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['timesheet_id'], ['timesheet.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_receipt_timesheet_id'), 'receipt', ['timesheet_id'], unique=False)
    op.create_table('timesheet_inventory_item',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('timesheet_id', sa.Integer(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('quantity', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['timesheet_id'], ['timesheet.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_timesheet_inventory_item_timesheet_id'), 'timesheet_inventory_item', ['timesheet_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_timesheet_inventory_item_timesheet_id'), table_name='timesheet_inventory_item')
    op.drop_table('timesheet_inventory_item')
    op.drop_index(op.f('ix_receipt_timesheet_id'), table_name='receipt')
    op.drop_table('receipt')
    op.drop_index(op.f('ix_inspection_photo_inspection_id'), table_name='inspection_photo')
    op.drop_table('inspection_photo')
    op.drop_index(op.f('ix_estimate_tooling_row_estimate_id'), table_name='estimate_tooling_row')
    op.drop_table('estimate_tooling_row')
    op.drop_index(op.f('ix_estimate_task_estimate_id'), table_name='estimate_task')
    op.drop_table('estimate_task')
    op.drop_index(op.f('ix_estimate_scaffolding_row_estimate_id'), table_name='estimate_scaffolding_row')
    op.drop_table('estimate_scaffolding_row')
    op.drop_index(op.f('ix_estimate_material_row_estimate_id'), table_name='estimate_material_row')
    op.drop_table('estimate_material_row')
    op.drop_index(op.f('ix_estimate_equipment_row_estimate_id'), table_name='estimate_equipment_row')
    op.drop_table('estimate_equipment_row')
    op.drop_index(op.f('ix_timesheet_worker_id'), table_name='timesheet')
    op.drop_index(op.f('ix_timesheet_job_id'), table_name='timesheet')
    op.drop_index(op.f('ix_timesheet_is_paid'), table_name='timesheet')
    op.drop_index(op.f('ix_timesheet_date'), table_name='timesheet')
    op.drop_table('timesheet')
    op.drop_index(op.f('ix_time_off_request_worker_id'), table_name='time_off_request')
    op.drop_index(op.f('ix_time_off_request_status'), table_name='time_off_request')
    op.drop_table('time_off_request')
    op.drop_index(op.f('ix_sms_log_job_id'), table_name='sms_log')
    op.drop_table('sms_log')
    op.drop_table('job_worker_schedule')
    op.drop_table('job_worker_link')
    op.drop_index(op.f('ix_job_photo_job_id'), table_name='job_photo')
    op.drop_table('job_photo')
    op.drop_index(op.f('ix_job_inspection_job_id'), table_name='job_inspection')
    op.drop_table('job_inspection')
    op.drop_index(op.f('ix_invoice_job_id'), table_name='invoice')
    op.drop_index(op.f('ix_invoice_invoice_number'), table_name='invoice')
    op.drop_table('invoice')
    op.drop_index(op.f('ix_estimate_job_id'), table_name='estimate')
    op.drop_index(op.f('ix_estimate_estimate_number'), table_name='estimate')
    op.drop_index(op.f('ix_estimate_client_id'), table_name='estimate')
    op.drop_table('estimate')
    op.drop_table('worker')
    op.drop_table('user_role_link')
    op.drop_index(op.f('ix_purchase_list_item_status'), table_name='purchase_list_item')
    op.drop_table('purchase_list_item')
    op.drop_index(op.f('ix_job_start_date'), table_name='job')
    op.drop_index(op.f('ix_job_is_completed'), table_name='job')
    op.drop_index(op.f('ix_job_client_id'), table_name='job')
    op.drop_table('job')
    op.drop_index(op.f('ix_user_username'), table_name='user')
    op.drop_index(op.f('ix_user_email'), table_name='user')
    op.drop_table('user')
    op.drop_index(op.f('ix_role_name'), table_name='role')
    op.drop_table('role')
    op.drop_index(op.f('ix_material_price_cache_query'), table_name='material_price_cache')
    op.drop_index(op.f('ix_material_price_cache_fetched_at'), table_name='material_price_cache')
    op.drop_table('material_price_cache')
    op.drop_index(op.f('ix_client_name'), table_name='client')
    op.drop_table('client')
    op.drop_table('app_settings')
