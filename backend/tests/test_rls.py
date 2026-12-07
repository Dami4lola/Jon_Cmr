"""
Postgres row-level security: what the database itself refuses, whatever the app does.

Runs only when TEST_POSTGRES_URL points at a Postgres server the tests may create a
database on, for example the local Docker one:

    TEST_POSTGRES_URL=postgresql://obatek:obatek_password@127.0.0.1:5433/postgres pytest tests/test_rls.py

It migrates a fresh `obatek_rls_test` database as the server's owner, gives `app_user` a
login on that server, and checks everything as `app_user`, the role the app connects as.
These tests talk SQL directly, so the app's own company filter (app/tenancy.py) plays
no part: they prove the database stops a query the app forgot to filter.
"""
import os
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from passlib.context import CryptContext
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, select

from app.models import (
    Client, Company, Job, PasswordResetToken, Plan, RefreshToken, Role, User, Worker,
)
from app.services.auth_lookup import active_company_ids
from app.tenancy import allow_all_companies, scope_to_company

TEST_POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not TEST_POSTGRES_URL, reason="needs TEST_POSTGRES_URL (a Postgres server)")

BACKEND_DIR = Path(__file__).resolve().parent.parent
TEST_DATABASE = "obatek_rls_test"
APP_USER_PASSWORD = "app-user-test-password"

ALPHA, BRAVO, SUSPENDED = 1, 2, 3
# Stored the way passwords from before argon2 were, so signing in also upgrades them.
OLD_STYLE_HASHES = {name: CryptContext(schemes=["bcrypt"]).hash(f"pw-{name}") for name in ("alpha", "bravo")}

# Shared by every company, or changed only by migrations. Every other table must
# keep companies apart.
GLOBAL_TABLES = {"alembic_version", "role", "material_price_cache", "plan", "feature", "plan_feature"}


def migrate(owner_url) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    with create_engine(owner_url).begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def seed(owner_url) -> None:
    """Two working companies and a suspended one, each with a full set of rows."""
    engine = create_engine(owner_url)
    with allow_all_companies(Session(engine)) as session:
        plan_id = session.exec(select(Plan.id).where(Plan.code == "standard")).one()
        session.add_all([Role(name="worker", description="Worker"), Role(name="manager", description="Manager")])
        for company_id, slug, status in ((ALPHA, "alpha", "active"), (BRAVO, "bravo", "active"), (SUSPENDED, "gone", "suspended")):
            session.add(Company(id=company_id, name=slug.title(), slug=slug, status=status, plan_id=plan_id))
        session.commit()
        session.execute(text("SELECT setval('company_id_seq', 10)"))
        session.commit()
        roles = session.exec(select(Role).order_by(Role.name)).all()

    for company_id, name in ((ALPHA, "alpha"), (BRAVO, "bravo")):
        with scope_to_company(Session(engine), company_id) as session:
            user = User(username=f"{name}_user", email=f"{name}@example.com", hashed_password=OLD_STYLE_HASHES[name],
                        roles=[session.merge(role) for role in roles])
            client = Client(name=f"{name} client", phone_number="555-0100", address="1 Main St")
            session.add_all([user, client])
            session.flush()
            worker = Worker(user_id=user.id, name=f"{name} worker", hourly_rate=Decimal("30.00"))
            job = Job(client_id=client.id, title=f"{name} job", assigned_workers=[worker])
            session.add_all([worker, job])
            session.add(PasswordResetToken(user_id=user.id, token_hash=f"reset-{name}",
                                           expires_at=datetime.utcnow() + timedelta(minutes=15)))
            session.add(RefreshToken(user_id=user.id, token_hash=f"refresh-{name}", family_id=f"family-{name}",
                                     expires_at=datetime.utcnow() + timedelta(days=7)))
            session.commit()
    engine.dispose()


@pytest.fixture(scope="module")
def owner_url():
    return make_url(TEST_POSTGRES_URL).set(database=TEST_DATABASE)


@pytest.fixture(scope="module")
def app_engine(owner_url):
    server = make_url(TEST_POSTGRES_URL)
    admin = create_engine(server, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))

    migrate(owner_url)
    seed(owner_url)
    with admin.connect() as connection:
        connection.execute(text(f"ALTER ROLE app_user WITH LOGIN PASSWORD '{APP_USER_PASSWORD}'"))

    engine = create_engine(owner_url.set(username="app_user", password=APP_USER_PASSWORD))
    yield engine

    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture
def db(app_engine):
    """A connection as app_user inside a transaction that is always rolled back."""
    with app_engine.connect() as connection:
        transaction = connection.begin()
        yield connection
        transaction.rollback()


def act_for(db, company_id: int) -> None:
    db.execute(text("SELECT set_config('app.current_company_id', :id, true)"), {"id": str(company_id)})


def count(db, sql: str, **params) -> int:
    return db.execute(text(sql), params).scalar_one()


def tables_with_company_id(db) -> list[str]:
    return list(db.execute(text("""
        SELECT table_name FROM information_schema.columns
        WHERE table_schema = 'public' AND column_name = 'company_id' ORDER BY table_name
    """)).scalars())


def refused(db, sql: str, **params) -> bool:
    """Runs a statement in a savepoint and reports whether Postgres refused it."""
    savepoint = db.begin_nested()
    try:
        db.execute(text(sql), params)
    except DBAPIError:
        savepoint.rollback()
        return True
    savepoint.rollback()
    return False


class TestEveryTableIsProtected:
    def test_every_table_except_the_shared_ones_forces_row_level_security(self, db):
        rows = db.execute(text("""
            SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
                   EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid AND p.polname = 'tenant_isolation')
            FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r'
        """)).all()

        unprotected = [name for name, enabled, forced, has_policy in rows
                       if name not in GLOBAL_TABLES and not (enabled and forced and has_policy)]

        assert unprotected == [], "add ENABLE and FORCE ROW LEVEL SECURITY and a tenant_isolation policy"

    def test_app_user_can_use_every_company_table(self, db):
        for table in tables_with_company_id(db):
            assert count(db, "SELECT has_table_privilege('app_user', :t, 'SELECT')::int", t=f'public."{table}"') == 1, table


class TestReading:
    def test_a_company_sees_only_its_own_rows_in_every_table(self, db):
        act_for(db, ALPHA)

        for table in tables_with_company_id(db):
            assert count(db, f'SELECT count(*) FROM "{table}" WHERE company_id <> :a', a=ALPHA) == 0, table
        for table in ("user", "client", "job", "worker", "refresh_token", "password_reset_token"):
            assert count(db, f'SELECT count(*) FROM "{table}"') == 1, table

    def test_with_no_company_set_every_table_is_empty(self, db):
        for table in tables_with_company_id(db) + ["company", "job_worker_link", "user_role_link"]:
            assert count(db, f'SELECT count(*) FROM "{table}"') == 0, table

    def test_the_company_table_shows_only_your_own_company(self, db):
        act_for(db, BRAVO)

        assert list(db.execute(text("SELECT slug FROM company")).scalars()) == ["bravo"]

    def test_links_show_only_your_own_jobs_workers_and_users(self, db):
        act_for(db, ALPHA)

        assert count(db, "SELECT count(*) FROM job_worker_link") == 1
        assert count(db, "SELECT count(*) FROM user_role_link") == 2
        assert count(db, """
            SELECT count(*) FROM job_worker_link l JOIN job j ON j.id = l.job_id WHERE j.title = 'bravo job'
        """) == 0


class TestWriting:
    def test_a_new_row_for_another_company_is_refused(self, db):
        act_for(db, ALPHA)

        assert refused(db, "INSERT INTO client (company_id, name, phone_number, address) VALUES (:b, 'x', '1', 'y')", b=BRAVO)

    def test_your_own_new_row_is_accepted_and_numbered(self, db):
        act_for(db, ALPHA)

        assert not refused(db, "INSERT INTO client (company_id, name, phone_number, address) VALUES (:a, 'x', '1', 'y')", a=ALPHA)

    def test_moving_a_row_to_another_company_is_refused(self, db):
        act_for(db, ALPHA)

        assert refused(db, "UPDATE client SET company_id = :b", b=BRAVO)

    def test_another_companys_rows_cannot_be_changed_or_deleted(self, db):
        act_for(db, ALPHA)

        assert db.execute(text("UPDATE client SET name = 'taken' WHERE company_id = :b"), {"b": BRAVO}).rowcount == 0
        assert db.execute(text("DELETE FROM job WHERE company_id = :b"), {"b": BRAVO}).rowcount == 0

    def test_a_link_to_another_companys_worker_is_refused(self, db):
        act_for(db, ALPHA)
        alpha_worker = db.execute(text("SELECT id FROM worker")).scalar_one()
        act_for(db, BRAVO)
        bravo_job = db.execute(text("SELECT id FROM job")).scalar_one()

        assert refused(db, "INSERT INTO job_worker_link (job_id, worker_id) VALUES (:job, :worker)",
                       job=bravo_job, worker=alpha_worker)


class TestCompanySettings:
    def test_a_company_may_change_its_own_rates_and_details(self, db):
        act_for(db, ALPHA)

        assert db.execute(text("UPDATE company SET labour_rate = 95, timezone = 'America/Halifax'")).rowcount == 1

    def test_a_company_cannot_change_its_own_status_or_plan(self, db):
        act_for(db, ALPHA)

        assert refused(db, "UPDATE company SET status = 'active'")
        assert refused(db, "UPDATE company SET plan_id = 1")

    def test_companies_are_created_and_deleted_only_outside_the_app_role(self, db):
        act_for(db, ALPHA)

        assert refused(db, "INSERT INTO company (name, slug) VALUES ('x', 'x')")
        assert refused(db, "DELETE FROM company")

    def test_plans_and_features_are_read_only(self, db):
        act_for(db, ALPHA)

        assert count(db, "SELECT count(*) FROM plan") == 1
        assert refused(db, "INSERT INTO plan (code, name) VALUES ('free', 'Free')")
        assert refused(db, "INSERT INTO company_feature_override (company_id, feature_id, enabled) VALUES (:a, 1, true)", a=ALPHA)

    def test_an_unknown_timezone_is_refused(self, db):
        act_for(db, ALPHA)

        assert refused(db, "UPDATE company SET timezone = 'Mars/Olympus_Mons'")

    def test_company_today_uses_the_companys_timezone(self, db):
        act_for(db, ALPHA)
        db.execute(text("UPDATE company SET timezone = 'Pacific/Kiritimati'"))

        expected = db.execute(text("SELECT (now() AT TIME ZONE 'Pacific/Kiritimati')::date")).scalar_one()

        assert db.execute(text("SELECT company_today()")).scalar_one() == expected


class TestBeforeSignIn:
    """The definer functions answer exactly their question, across companies, and nothing else."""

    def test_login_lookup_finds_a_user_in_any_company(self, db):
        row = db.execute(text("SELECT * FROM auth_login_lookup('bravo_user')")).one()

        assert (row.company_id, row.user_is_active, row.company_status) == (BRAVO, True, "active")
        assert row.hashed_password.startswith(("$2b$", "$argon2id$"))

    def test_login_lookup_of_an_unknown_user_returns_nothing(self, db):
        assert db.execute(text("SELECT * FROM auth_login_lookup('nobody')")).all() == []

    def test_reset_request_lookup_finds_the_account_by_email(self, db):
        assert db.execute(text("SELECT company_id FROM auth_reset_request_lookup('alpha@example.com')")).scalar_one() == ALPHA

    def test_reset_token_lookup_finds_the_token_by_its_hash(self, db):
        row = db.execute(text("SELECT * FROM auth_reset_token_lookup('reset-bravo')")).one()

        assert row.company_id == BRAVO and row.used_at is None

    def test_public_company_lookup_by_slug(self, db):
        row = db.execute(text("SELECT * FROM public_company_by_slug('alpha')")).one()

        assert (row.id, row.name, row.status) == (ALPHA, "Alpha", "active")

    def test_active_companies_leave_out_suspended_ones(self, db):
        assert list(db.execute(text("SELECT * FROM active_company_ids()")).scalars()) == [ALPHA, BRAVO]

    def test_app_user_cannot_become_auth_lookup(self, db):
        assert refused(db, "SET ROLE auth_lookup")

    def test_app_user_cannot_read_passwords_without_a_company(self, db):
        assert db.execute(text('SELECT hashed_password FROM "user"')).all() == []

    def test_app_user_cannot_change_the_functions(self, db):
        assert refused(db, "CREATE OR REPLACE FUNCTION active_company_ids() RETURNS SETOF integer LANGUAGE sql AS 'SELECT 1'")


class TestSessions:
    def test_the_company_setting_ends_with_the_transaction(self, app_engine):
        """
        set_config(..., true) lasts one transaction, so after a commit the connection
        sees nothing until the company is set again. The app re-sets it at the start
        of every transaction for this reason.
        """
        with app_engine.connect() as connection:
            with connection.begin():
                act_for(connection, ALPHA)
                assert count(connection, "SELECT count(*) FROM job") == 1
            with connection.begin():
                assert count(connection, "SELECT count(*) FROM job") == 0


class TestTheAppAsAppUser:
    """The real API, connected as app_user, so every query it makes is under row-level security."""

    @pytest.fixture
    def api(self, app_engine, monkeypatch):
        from app.main import app
        from app.api import auth as auth_api
        from app.api import deps

        def app_user_session():
            with Session(app_engine) as session:
                yield session

        self.emailed = []
        monkeypatch.setattr(auth_api, "send_password_reset_email", lambda email, token, company_name: self.emailed.append(token))
        app.dependency_overrides[deps.get_session] = app_user_session
        yield TestClient(app)
        app.dependency_overrides.clear()

    def sign_in(self, api, name, password=None):
        response = api.post("/api/auth/login", data={"username": f"{name}_user", "password": password or f"pw-{name}"})
        assert response.status_code == 200, response.text
        return response.json()

    def headers(self, tokens):
        return {"Authorization": f"Bearer {tokens['access_token']}"}

    def test_signing_in_finds_the_person_and_shows_only_their_company(self, api):
        alpha = self.headers(self.sign_in(api, "alpha"))

        assert api.get("/api/auth/me", headers=alpha).json()["username"] == "alpha_user"
        assert api.get("/api/company", headers=alpha).json()["slug"] == "alpha"
        assert [job["title"] for job in api.get("/api/jobs/", headers=alpha).json()] == ["alpha job"]

    def test_another_companys_job_is_not_found(self, api, db):
        act_for(db, BRAVO)
        bravo_job = db.execute(text("SELECT id FROM job")).scalar_one()
        alpha = self.headers(self.sign_in(api, "alpha"))

        assert api.get(f"/api/jobs/{bravo_job}", headers=alpha).status_code == 404

    def test_signing_in_upgrades_an_old_password_hash(self, api, app_engine):
        self.sign_in(api, "alpha")

        with app_engine.connect() as connection, connection.begin():
            act_for(connection, ALPHA)
            stored = connection.execute(text('SELECT hashed_password FROM "user"')).scalar_one()
        assert stored.startswith("$argon2id$")

    def test_refreshing_rotates_the_token_under_row_level_security(self, api):
        tokens = self.sign_in(api, "alpha")

        renewed = api.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})

        assert renewed.status_code == 200, renewed.text
        assert api.get("/api/auth/me", headers=self.headers(renewed.json())).status_code == 200

    def test_a_password_reset_link_works_across_the_sign_in_boundary(self, api):
        assert api.post("/api/auth/forgot-password", json={"email": "bravo@example.com"}).status_code == 200

        reset = api.post("/api/auth/reset-password", json={"token": self.emailed[-1], "new_password": "new-bravo-pw"})

        assert reset.status_code == 200, reset.text
        self.sign_in(api, "bravo", "new-bravo-pw")

    def test_sign_up_sees_every_existing_username_and_both_companies(self, api):
        taken = api.post("/api/auth/register", json={
            "username": "alpha_user", "email": "x@example.com", "password": "secret12", "name": "X"})
        closed = api.post("/api/auth/register", json={
            "username": "fresh", "email": "fresh@example.com", "password": "secret12", "name": "Fresh"})

        assert taken.json()["detail"] == "Username already registered"
        assert closed.json()["detail"] == "Sign-up is closed. Ask your manager for an invite."

    def test_the_scheduler_lists_active_companies(self, app_engine):
        with Session(app_engine) as session:
            assert active_company_ids(session) == [ALPHA, BRAVO]


class TestTransactions:
    def test_the_company_carries_over_a_commit(self, app_engine):
        with scope_to_company(Session(app_engine), ALPHA) as session:
            assert len(session.exec(select(Job)).all()) == 1
            session.commit()
            assert len(session.exec(select(Job)).all()) == 1

    def test_scoping_partway_through_a_transaction_applies_at_once(self, app_engine):
        with Session(app_engine) as session:
            session.exec(select(Role)).all()
            scope_to_company(session, BRAVO)

            assert [job.title for job in session.exec(select(Job)).all()] == ["bravo job"]


class TestLinksStayInsideOneCompany:
    """
    A foreign key is checked without row-level security, so only the company-wide
    foreign keys from 0103 stop a row from pointing at another company's row.
    """

    def ids_in(self, connection, company_id, table):
        act_for(connection, company_id)
        return connection.execute(text(f'SELECT id FROM "{table}"')).scalar_one()

    def test_every_link_between_company_tables_includes_the_company(self, db):
        rows = db.execute(text("""
            WITH company_tables AS (
              SELECT c.oid FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid
              WHERE a.attname = 'company_id' AND c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'
            )
            SELECT f.conrelid::regclass::text, a.attname,
                   EXISTS (
                     SELECT 1 FROM pg_constraint g
                     WHERE g.contype = 'f' AND g.conrelid = f.conrelid AND g.confrelid = f.confrelid
                       AND array_length(g.conkey, 1) = 2
                       AND g.conkey[2] = f.conkey[1]
                       AND (SELECT attname FROM pg_attribute WHERE attrelid = g.conrelid AND attnum = g.conkey[1]) = 'company_id'
                   )
            FROM pg_constraint f
            JOIN pg_attribute a ON a.attrelid = f.conrelid AND a.attnum = f.conkey[1]
            WHERE f.contype = 'f' AND array_length(f.conkey, 1) = 1 AND a.attname <> 'company_id'
              AND f.conrelid IN (SELECT oid FROM company_tables) AND f.confrelid IN (SELECT oid FROM company_tables)
        """)).all()

        missing = [f"{table}.{column}" for table, column, covered in rows if not covered]

        assert len(rows) >= 28
        assert missing == [], "add a (company_id, column) foreign key, as in 0103"

    def test_the_app_cannot_point_its_job_at_another_companys_client(self, db):
        bravo_client = self.ids_in(db, BRAVO, "client")
        act_for(db, ALPHA)

        assert refused(db, "UPDATE job SET client_id = :client", client=bravo_client)

    def test_not_even_the_database_owner_can(self, owner_url):
        with create_engine(owner_url).connect() as owner:
            assert refused(owner, """
                UPDATE job SET client_id = (SELECT id FROM client WHERE company_id = :b) WHERE company_id = :a
            """, a=ALPHA, b=BRAVO)

    def test_links_inside_the_company_still_work(self, db):
        alpha_client = self.ids_in(db, ALPHA, "client")

        assert not refused(db, "UPDATE job SET client_id = :client", client=alpha_client)
