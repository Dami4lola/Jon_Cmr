"""links between company tables must stay inside one company (Postgres only)

A foreign key only checks that the row it points at exists, and Postgres checks it
without row-level security, so on its own job.client_id could name another company's
client. Each link between two company tables gets a second foreign key that includes
company_id, (child.company_id, child.x_id) -> (parent.company_id, parent.id), so the
database refuses a link to another company's row whoever writes it.

The original one-column foreign keys and the models' relationships stay as they are.
These constraints exist only on Postgres and are left out of autogenerate by name
(alembic/env.py). tests/test_rls.py fails if a new link between company tables is
added without one.

All the original keys are ON DELETE NO ACTION, and a link whose column is NULL isn't
checked (MATCH SIMPLE), so deleting and unlinking behave as before.

Revision ID: 0103_same_company_links
Revises: 0102_row_level_security
Create Date: 2026-12-06 12:00:00

"""
from typing import Sequence, Union

from alembic import op


revision: str = '0103_same_company_links'
down_revision: Union[str, None] = '0102_row_level_security'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (child table, column, parent table)
LINKS = [
    ('estimate', 'client_id', 'client'),
    ('estimate', 'job_id', 'job'),
    ('estimate_equipment_row', 'estimate_id', 'estimate'),
    ('estimate_material_row', 'estimate_id', 'estimate'),
    ('estimate_scaffolding_row', 'estimate_id', 'estimate'),
    ('estimate_task', 'estimate_id', 'estimate'),
    ('estimate_tooling_row', 'estimate_id', 'estimate'),
    ('inspection_photo', 'inspection_id', 'job_inspection'),
    ('invoice', 'job_id', 'job'),
    ('job', 'client_id', 'client'),
    ('job_inspection', 'job_id', 'job'),
    ('job_photo', 'job_id', 'job'),
    ('job_worker_schedule', 'job_id', 'job'),
    ('job_worker_schedule', 'worker_id', 'worker'),
    ('password_reset_token', 'user_id', 'user'),
    ('purchase_list_item', 'added_by_id', 'user'),
    ('purchase_list_item', 'purchased_by_id', 'user'),
    ('receipt', 'timesheet_id', 'timesheet'),
    ('refresh_token', 'replaced_by_id', 'refresh_token'),
    ('refresh_token', 'user_id', 'user'),
    ('sms_log', 'client_id', 'client'),
    ('sms_log', 'job_id', 'job'),
    ('time_off_request', 'reviewed_by_id', 'user'),
    ('time_off_request', 'worker_id', 'worker'),
    ('timesheet', 'job_id', 'job'),
    ('timesheet', 'worker_id', 'worker'),
    ('timesheet_inventory_item', 'timesheet_id', 'timesheet'),
    ('worker', 'user_id', 'user'),
]

PARENTS = sorted({parent for _, _, parent in LINKS})


def _on_postgres() -> bool:
    return op.get_bind().dialect.name == 'postgresql'


def upgrade() -> None:
    if not _on_postgres():
        return
    for parent in PARENTS:
        op.create_unique_constraint(f'uq_{parent}_company_id_id', parent, ['company_id', 'id'])
    for child, column, parent in LINKS:
        op.create_foreign_key(
            f'fk_{child}_{column}_same_company', child, parent,
            ['company_id', column], ['company_id', 'id'],
        )


def downgrade() -> None:
    if not _on_postgres():
        return
    for child, column, _ in LINKS:
        op.drop_constraint(f'fk_{child}_{column}_same_company', child, type_='foreignkey')
    for parent in PARENTS:
        op.drop_constraint(f'uq_{parent}_company_id_id', parent, type_='unique')
