"""plans, token tables, company status and timezone, and row-level security on Postgres

On Postgres every company-owned table gets FORCE ROW LEVEL SECURITY with a policy that
shows only the rows of the company named in the `app.current_company_id` setting, so a
missing filter in the app returns nothing instead of another company's data. The app
connects as `app_user`, which has no way around the policies. Superusers (the role that
runs migrations) are not subject to them.

Work done before anyone is signed in goes through SECURITY DEFINER functions owned by
`auth_lookup`, a role that can't log in and can read only the columns those functions
return. Company sign-up gets its function in the onboarding step, when there is a page
to call it.

SQLite (local dev and tests) gets the tables and columns only.

Revision ID: 0102_row_level_security
Revises: 0101_companies
Create Date: 2026-12-06 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel
from sqlalchemy.dialects import postgresql


revision: str = '0102_row_level_security'
down_revision: Union[str, None] = '0101_companies'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COMPANY_TABLES = [
    'app_settings', 'client', 'company_feature_override', 'estimate',
    'estimate_equipment_row', 'estimate_material_row', 'estimate_scaffolding_row',
    'estimate_task', 'estimate_tooling_row', 'inspection_photo', 'invoice', 'job',
    'job_inspection', 'job_photo', 'job_worker_schedule', 'password_reset_token',
    'purchase_list_item', 'receipt', 'refresh_token', 'sms_log', 'time_off_request',
    'timesheet', 'timesheet_inventory_item', 'user', 'worker',
]

# Tables every company reads but only migrations and platform functions change.
READ_ONLY_TABLES = ['plan', 'feature', 'plan_feature', 'company_feature_override']

# What a company admin may change about their own company.
COMPANY_EDITABLE_COLUMNS = [
    'name', 'legal_name', 'office_address', 'phone', 'email', 'hst_number', 'logo_s3_key',
    'timezone', 'settings', 'hst_rate', 'labour_rate', 'redseal_rate', 'billable_km_rate',
    'km_rate_own_vehicle', 'minimum_hours', 'company_card_digits',
]

DEFINER_FUNCTIONS = [
    'auth_login_lookup(text)',
    'auth_reset_request_lookup(text)',
    'auth_reset_token_lookup(text)',
    'public_company_by_slug(text)',
    'active_company_ids()',
]

JSON_TYPE = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')


def upgrade() -> None:
    _create_plans()
    _add_company_columns()
    _create_token_tables()
    if op.get_bind().dialect.name == 'postgresql':
        _create_roles()
        _create_company_functions()
        _enable_row_level_security()
        _grant_app_user()
        _create_definer_functions()


def downgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        _drop_postgres_security()
    op.drop_table('password_reset_token')
    op.drop_table('refresh_token')
    _drop_company_columns()
    op.drop_table('company_feature_override')
    op.drop_table('plan_feature')
    op.drop_table('feature')
    op.drop_table('plan')


def _create_plans() -> None:
    op.create_table('plan',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sqlmodel.sql.sqltypes.AutoString(length=50), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_plan_code'), 'plan', ['code'], unique=True)
    op.create_table('feature',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('code', sqlmodel.sql.sqltypes.AutoString(length=50), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=100), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_feature_code'), 'feature', ['code'], unique=True)
    op.create_table('plan_feature',
    sa.Column('plan_id', sa.Integer(), nullable=False),
    sa.Column('feature_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['feature_id'], ['feature.id'], ),
    sa.ForeignKeyConstraint(['plan_id'], ['plan.id'], ),
    sa.PrimaryKeyConstraint('plan_id', 'feature_id')
    )
    op.create_table('company_feature_override',
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('feature_id', sa.Integer(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('note', sqlmodel.sql.sqltypes.AutoString(length=200), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['company.id'], ),
    sa.ForeignKeyConstraint(['feature_id'], ['feature.id'], ),
    sa.PrimaryKeyConstraint('company_id', 'feature_id')
    )
    # The estimator is a paid add-on, so the standard plan doesn't include it.
    op.execute("INSERT INTO plan (code, name) VALUES ('standard', 'Standard')")
    op.execute("INSERT INTO feature (code, name) VALUES ('estimator', 'Estimate calculator')")


def _add_company_columns() -> None:
    with op.batch_alter_table('company') as batch:
        batch.add_column(sa.Column('status', sqlmodel.sql.sqltypes.AutoString(length=20), nullable=False, server_default='active'))
        batch.add_column(sa.Column('timezone', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False, server_default='America/Toronto'))
        batch.add_column(sa.Column('settings', JSON_TYPE, nullable=False, server_default='{}'))
        batch.add_column(sa.Column('plan_id', sa.Integer(), nullable=True))
    op.execute("UPDATE company SET status = CASE WHEN is_active THEN 'active' ELSE 'suspended' END")
    op.execute("UPDATE company SET plan_id = (SELECT id FROM plan WHERE code = 'standard')")
    with op.batch_alter_table('company') as batch:
        batch.alter_column('plan_id', existing_type=sa.Integer(), nullable=False)
        batch.create_index(batch.f('ix_company_plan_id'), ['plan_id'], unique=False)
        batch.create_foreign_key('fk_company_plan_id', 'plan', ['plan_id'], ['id'])
        batch.create_check_constraint('ck_company_status', "status IN ('trial', 'active', 'suspended', 'cancelled')")
        batch.drop_column('is_active')


def _drop_company_columns() -> None:
    with op.batch_alter_table('company') as batch:
        batch.add_column(sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.execute("UPDATE company SET is_active = status IN ('trial', 'active')")
    with op.batch_alter_table('company') as batch:
        batch.drop_constraint('ck_company_status', type_='check')
        batch.drop_constraint('fk_company_plan_id', type_='foreignkey')
        batch.drop_index(batch.f('ix_company_plan_id'))
        batch.drop_column('plan_id')
        batch.drop_column('settings')
        batch.drop_column('timezone')
        batch.drop_column('status')


def _create_token_tables() -> None:
    op.create_table('refresh_token',
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('family_id', sqlmodel.sql.sqltypes.AutoString(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('last_activity_at', sa.DateTime(), nullable=False),
    sa.Column('replaced_at', sa.DateTime(), nullable=True),
    sa.Column('replaced_by_id', sa.Integer(), nullable=True),
    sa.Column('revoked_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['company.id'], ),
    sa.ForeignKeyConstraint(['replaced_by_id'], ['refresh_token.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_refresh_token_company_id'), 'refresh_token', ['company_id'], unique=False)
    op.create_index(op.f('ix_refresh_token_family_id'), 'refresh_token', ['family_id'], unique=False)
    op.create_index(op.f('ix_refresh_token_token_hash'), 'refresh_token', ['token_hash'], unique=True)
    op.create_index(op.f('ix_refresh_token_user_id'), 'refresh_token', ['user_id'], unique=False)
    op.create_table('password_reset_token',
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('used_at', sa.DateTime(), nullable=True),
    sa.ForeignKeyConstraint(['company_id'], ['company.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_password_reset_token_company_id'), 'password_reset_token', ['company_id'], unique=False)
    op.create_index(op.f('ix_password_reset_token_token_hash'), 'password_reset_token', ['token_hash'], unique=True)
    op.create_index(op.f('ix_password_reset_token_user_id'), 'password_reset_token', ['user_id'], unique=False)


def _create_roles() -> None:
    # Roles belong to the whole server, not one database, so another database on the
    # same server may already have made them.
    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'app_user') THEN
            CREATE ROLE app_user NOLOGIN NOSUPERUSER NOBYPASSRLS;
          END IF;
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'auth_lookup') THEN
            CREATE ROLE auth_lookup NOLOGIN NOSUPERUSER NOBYPASSRLS;
          END IF;
        END $$
    """)


def _create_company_functions() -> None:
    op.execute("""
        CREATE FUNCTION current_company_id() RETURNS integer
        LANGUAGE sql STABLE AS
        $$ SELECT NULLIF(current_setting('app.current_company_id', true), '')::integer $$
    """)
    op.execute("""
        CREATE FUNCTION company_today() RETURNS date
        LANGUAGE sql STABLE AS
        $$ SELECT (now() AT TIME ZONE timezone)::date FROM company WHERE id = current_company_id() $$
    """)
    op.execute("""
        CREATE FUNCTION check_company_timezone() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_timezone_names WHERE name = NEW.timezone) THEN
            RAISE EXCEPTION 'Unknown timezone: %', NEW.timezone USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$
    """)
    op.execute("""
        CREATE TRIGGER company_timezone_valid
        BEFORE INSERT OR UPDATE OF timezone ON company
        FOR EACH ROW EXECUTE FUNCTION check_company_timezone()
    """)


def _enable_row_level_security() -> None:
    for table in COMPANY_TABLES:
        op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" FORCE ROW LEVEL SECURITY')
        op.execute(f"""
            CREATE POLICY tenant_isolation ON "{table}"
            USING (company_id = current_company_id())
            WITH CHECK (company_id = current_company_id())
        """)

    op.execute('ALTER TABLE company ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE company FORCE ROW LEVEL SECURITY')
    op.execute("""
        CREATE POLICY tenant_isolation ON company
        USING (id = current_company_id())
        WITH CHECK (id = current_company_id())
    """)

    # The link tables carry no company_id: a link is visible when both rows it joins
    # are, and those rows are already filtered by company.
    op.execute('ALTER TABLE job_worker_link ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE job_worker_link FORCE ROW LEVEL SECURITY')
    op.execute("""
        CREATE POLICY tenant_isolation ON job_worker_link
        USING (EXISTS (SELECT 1 FROM job WHERE job.id = job_worker_link.job_id)
               AND EXISTS (SELECT 1 FROM worker WHERE worker.id = job_worker_link.worker_id))
        WITH CHECK (EXISTS (SELECT 1 FROM job WHERE job.id = job_worker_link.job_id)
                    AND EXISTS (SELECT 1 FROM worker WHERE worker.id = job_worker_link.worker_id))
    """)
    op.execute('ALTER TABLE user_role_link ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE user_role_link FORCE ROW LEVEL SECURITY')
    op.execute("""
        CREATE POLICY tenant_isolation ON user_role_link
        USING (EXISTS (SELECT 1 FROM "user" WHERE "user".id = user_role_link.user_id))
        WITH CHECK (EXISTS (SELECT 1 FROM "user" WHERE "user".id = user_role_link.user_id))
    """)

    # auth_lookup reads across companies, but only through its functions and only the
    # columns granted to it below.
    for table in ('company', 'user', 'password_reset_token'):
        op.execute(f'CREATE POLICY auth_lookup_read ON "{table}" FOR SELECT TO auth_lookup USING (true)')


def _grant_app_user() -> None:
    op.execute('GRANT USAGE ON SCHEMA public TO app_user, auth_lookup')
    op.execute('GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user')
    op.execute('GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user')
    op.execute('REVOKE ALL ON alembic_version FROM app_user')
    for table in READ_ONLY_TABLES:
        op.execute(f'REVOKE INSERT, UPDATE, DELETE ON "{table}" FROM app_user')
    # The app adds any missing role at startup; nothing changes or removes one.
    op.execute('REVOKE UPDATE, DELETE ON role FROM app_user')
    op.execute('REVOKE INSERT, UPDATE, DELETE ON company FROM app_user')
    op.execute(f'GRANT UPDATE ({", ".join(COMPANY_EDITABLE_COLUMNS)}) ON company TO app_user')
    # Tables added by later migrations are usable straight away, and still need their
    # own policy (tests/test_rls.py fails until they have one).
    op.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user')
    op.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user')

    op.execute('GRANT SELECT (id, company_id, username, email, hashed_password, is_active) ON "user" TO auth_lookup')
    op.execute('GRANT SELECT (id, name, slug, logo_s3_key, status) ON company TO auth_lookup')
    op.execute('GRANT SELECT (id, company_id, user_id, token_hash, expires_at, used_at) ON password_reset_token TO auth_lookup')


def _create_definer_functions() -> None:
    definer = "LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, public"
    op.execute(f"""
        CREATE FUNCTION auth_login_lookup(p_username text)
        RETURNS TABLE (user_id integer, company_id integer, hashed_password text,
                       user_is_active boolean, company_status text)
        {definer} AS $$
          SELECT u.id, u.company_id, u.hashed_password::text, u.is_active, c.status::text
          FROM "user" u JOIN company c ON c.id = u.company_id
          WHERE u.username = p_username
        $$
    """)
    op.execute(f"""
        CREATE FUNCTION auth_reset_request_lookup(p_email text)
        RETURNS TABLE (user_id integer, company_id integer, user_is_active boolean)
        {definer} AS $$
          SELECT u.id, u.company_id, u.is_active FROM "user" u WHERE u.email = p_email
        $$
    """)
    op.execute(f"""
        CREATE FUNCTION auth_reset_token_lookup(p_token_hash text)
        RETURNS TABLE (token_id integer, user_id integer, company_id integer,
                       expires_at timestamp, used_at timestamp)
        {definer} AS $$
          SELECT t.id, t.user_id, t.company_id, t.expires_at, t.used_at
          FROM password_reset_token t WHERE t.token_hash = p_token_hash
        $$
    """)
    op.execute(f"""
        CREATE FUNCTION public_company_by_slug(p_slug text)
        RETURNS TABLE (id integer, name text, slug text, logo_s3_key text, status text)
        {definer} AS $$
          SELECT c.id, c.name::text, c.slug::text, c.logo_s3_key::text, c.status::text
          FROM company c WHERE c.slug = p_slug
        $$
    """)
    op.execute(f"""
        CREATE FUNCTION active_company_ids() RETURNS SETOF integer
        {definer} AS $$
          SELECT c.id FROM company c WHERE c.status IN ('trial', 'active') ORDER BY c.id
        $$
    """)

    for function in DEFINER_FUNCTIONS:
        op.execute(f'REVOKE EXECUTE ON FUNCTION {function} FROM PUBLIC')
        op.execute(f'GRANT EXECUTE ON FUNCTION {function} TO app_user')

    # Handing a function to auth_lookup needs CREATE on the schema for that role and, for
    # a migration role that isn't a superuser, membership in it. Both are taken back.
    op.execute('GRANT CREATE ON SCHEMA public TO auth_lookup')
    op.execute("""
        DO $$ BEGIN
          IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
            EXECUTE format('GRANT auth_lookup TO %I WITH INHERIT FALSE, SET TRUE', current_user);
          END IF;
        END $$
    """)
    for function in DEFINER_FUNCTIONS:
        op.execute(f'ALTER FUNCTION {function} OWNER TO auth_lookup')
    op.execute('REVOKE CREATE ON SCHEMA public FROM auth_lookup')


def _drop_postgres_security() -> None:
    for function in DEFINER_FUNCTIONS:
        op.execute(f'DROP FUNCTION IF EXISTS {function}')
    for table in ('company', 'user', 'password_reset_token'):
        op.execute(f'DROP POLICY IF EXISTS auth_lookup_read ON "{table}"')
    for table in COMPANY_TABLES + ['company', 'job_worker_link', 'user_role_link']:
        op.execute(f'DROP POLICY IF EXISTS tenant_isolation ON "{table}"')
        op.execute(f'ALTER TABLE "{table}" NO FORCE ROW LEVEL SECURITY')
        op.execute(f'ALTER TABLE "{table}" DISABLE ROW LEVEL SECURITY')
    op.execute('DROP TRIGGER IF EXISTS company_timezone_valid ON company')
    op.execute('DROP FUNCTION IF EXISTS check_company_timezone()')
    op.execute('DROP FUNCTION IF EXISTS company_today()')
    op.execute('DROP FUNCTION IF EXISTS current_company_id()')

    op.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM app_user')
    op.execute('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM app_user')
    op.execute('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM app_user, auth_lookup')
    op.execute('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM app_user, auth_lookup')
    op.execute('REVOKE ALL ON SCHEMA public FROM app_user, auth_lookup')
    # Another database on the server may still use the roles; then they stay.
    op.execute("""
        DO $$ BEGIN
          DROP ROLE IF EXISTS app_user;
          DROP ROLE IF EXISTS auth_lookup;
        EXCEPTION WHEN dependent_objects_still_exist THEN
          RAISE NOTICE 'app_user and auth_lookup are still used elsewhere on this server; kept';
        END $$
    """)
