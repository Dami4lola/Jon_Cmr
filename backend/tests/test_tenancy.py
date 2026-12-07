"""
Two companies in one database must never see or change each other's rows.

Everything goes through the real login, so the company comes from the signed-in user
exactly as it does in production.
"""
import os
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.main import app  # noqa: E402
from app.api import deps  # noqa: E402
from app.models import Client, Company, Job, JobWorkerSchedule, Role, Timesheet, User, Worker  # noqa: E402
from app.seed import ROLES  # noqa: E402
from app.services.auth import get_password_hash  # noqa: E402
from app.tenancy import CompanyScopeError, allow_all_companies  # noqa: E402
from tests.helpers import add_company, company_session  # noqa: E402

PASSWORD = "secret-password"
COMPANY_A, COMPANY_B = 1, 2


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Role(**role) for role in ROLES)
        session.commit()
    add_company(engine, COMPANY_A, "alpha")
    add_company(engine, COMPANY_B, "bravo")
    return engine


@pytest.fixture
def client(engine):
    def override_get_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[deps.get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def seed_company(engine, company_id, prefix):
    """A manager, a worker on one job, and that job's client and timesheet."""
    with company_session(engine, company_id) as session:
        roles = {role.name: role for role in session.exec(select(Role)).all()}
        manager = User(username=f"{prefix}_manager", email=f"{prefix}_manager@example.com",
                       hashed_password=get_password_hash(PASSWORD), roles=[roles["manager"]])
        worker_user = User(username=f"{prefix}_worker", email=f"{prefix}_worker@example.com",
                           hashed_password=get_password_hash(PASSWORD), roles=[roles["worker"]])
        session.add_all([manager, worker_user])
        session.flush()
        worker = Worker(user_id=worker_user.id, name=f"{prefix} worker", hourly_rate=Decimal("30.00"))
        customer = Client(name=f"{prefix} client", address="1 Main St", phone_number="613-555-0100")
        session.add_all([worker, customer])
        session.flush()
        job = Job(title=f"{prefix} job", client_id=customer.id, assigned_workers=[worker])
        session.add(job)
        session.flush()
        session.add(Timesheet(worker_id=worker.id, job_id=job.id, date=date.today(), hours_worked=Decimal("5")))
        session.commit()
        return {"job_id": job.id, "client_id": customer.id, "worker_id": worker.id}


def auth(client, username):
    response = client.post("/api/auth/login", data={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def two_companies(engine, client):
    alpha = seed_company(engine, COMPANY_A, "alpha")
    bravo = seed_company(engine, COMPANY_B, "bravo")
    alpha["manager"] = auth(client, "alpha_manager")
    alpha["worker"] = auth(client, "alpha_worker")
    bravo["manager"] = auth(client, "bravo_manager")
    return alpha, bravo


class TestReading:
    def test_lists_only_show_your_own_company(self, client, two_companies):
        alpha, bravo = two_companies

        jobs = client.get("/api/jobs/", headers=bravo["manager"]).json()
        clients = client.get("/api/clients/", headers=bravo["manager"]).json()
        workers = client.get("/api/workers/", headers=bravo["manager"]).json()
        timesheets = client.get("/api/timesheets/", headers=bravo["manager"]).json()

        assert [job["title"] for job in jobs] == ["bravo job"]
        assert [c["name"] for c in clients] == ["bravo client"]
        assert [w["name"] for w in workers] == ["bravo worker"]
        assert [t["job"]["id"] for t in timesheets] == [bravo["job_id"]]

    def test_another_companys_records_are_not_found(self, client, two_companies):
        alpha, bravo = two_companies

        assert client.get(f"/api/jobs/{alpha['job_id']}", headers=bravo["manager"]).status_code == 404
        assert client.get(f"/api/clients/{alpha['client_id']}", headers=bravo["manager"]).status_code == 404
        assert client.get(f"/api/workers/{alpha['worker_id']}", headers=bravo["manager"]).status_code == 404


class TestWriting:
    def test_new_rows_land_in_the_signed_in_users_company(self, client, engine, two_companies):
        alpha, bravo = two_companies

        response = client.post("/api/clients/", headers=bravo["manager"],
                               json={"name": "New client", "address": "2 Main St", "phone_number": "613-555-0101"})

        assert response.status_code == 201, response.text
        with allow_all_companies(Session(engine)) as session:
            assert session.get(Client, response.json()["id"]).company_id == COMPANY_B

    def test_cannot_put_another_companys_worker_on_a_job(self, client, two_companies):
        alpha, bravo = two_companies

        response = client.put(f"/api/jobs/{bravo['job_id']}", headers=bravo["manager"],
                              json={"assigned_worker_ids": [alpha["worker_id"]]})

        assert response.status_code == 400

    def test_cannot_schedule_another_companys_worker_on_a_new_job(self, client, two_companies):
        alpha, bravo = two_companies

        response = client.post("/api/jobs/", headers=bravo["manager"], json={
            "title": "Sneaky", "client_id": bravo["client_id"],
            "worker_schedule": [{"worker_id": alpha["worker_id"], "date": date.today().isoformat()}],
        })

        assert response.status_code == 400

    def test_cannot_move_a_job_to_another_companys_client(self, client, two_companies):
        alpha, bravo = two_companies

        response = client.put(f"/api/jobs/{bravo['job_id']}", headers=bravo["manager"],
                              json={"client_id": alpha["client_id"]})

        assert response.status_code == 404

    def test_cannot_log_time_on_another_companys_job(self, client, two_companies):
        alpha, bravo = two_companies

        response = client.post("/api/timesheets/", headers=alpha["worker"], json={
            "job_id": bravo["job_id"], "date": date.today().isoformat(), "hours_worked": 5,
        })

        assert response.status_code == 404

    def test_invoice_numbers_count_separately_per_company(self, client, two_companies):
        alpha, bravo = two_companies
        year = date.today().year

        first_alpha = client.post(f"/api/invoices/job/{alpha['job_id']}", headers=alpha["manager"], json={})
        first_bravo = client.post(f"/api/invoices/job/{bravo['job_id']}", headers=bravo["manager"], json={})

        assert first_alpha.json()["invoice_number"] == f"INV-{year}-0001"
        assert first_bravo.json()["invoice_number"] == f"INV-{year}-0001"

    def test_settings_belong_to_one_company(self, client, two_companies):
        alpha, bravo = two_companies

        client.put("/api/settings/invoice-start-number", headers=alpha["manager"], json={"value": 500})

        assert client.get("/api/settings/invoice-start-number", headers=alpha["manager"]).json() == {"value": 500}
        assert client.get("/api/settings/invoice-start-number", headers=bravo["manager"]).json() == {"value": 1}


class TestCompanyAccess:
    def test_a_suspended_company_is_locked_out(self, client, engine, two_companies):
        alpha, bravo = two_companies
        with Session(engine) as session:
            session.get(Company, COMPANY_B).status = "suspended"
            session.commit()

        assert client.get("/api/jobs/", headers=bravo["manager"]).status_code == 403
        assert client.get("/api/jobs/", headers=alpha["manager"]).status_code == 200

    def test_self_sign_up_is_closed_once_there_are_two_companies(self, client, two_companies):
        response = client.post("/api/auth/register", json={
            "username": "drifter", "email": "drifter@example.com", "password": "secret12", "name": "Drifter",
        })

        assert response.status_code == 400

    def test_public_quick_quote_is_closed_once_there_are_two_companies(self, client, two_companies):
        response = client.post("/api/estimates/quick-quote", json={
            "job_type": "general", "area_sqft": 100, "address": "1 Main St",
        })

        assert response.status_code == 404


class TestSessionGuards:
    def test_a_session_with_no_company_refuses_to_read_company_data(self, engine):
        with Session(engine) as session, pytest.raises(CompanyScopeError):
            session.exec(select(Client)).all()

    def test_a_session_with_no_company_refuses_a_row_without_one(self, engine):
        with allow_all_companies(Session(engine)) as session, pytest.raises(CompanyScopeError):
            session.add(Client(name="Orphan", address="1 Main St"))
            session.commit()

    def test_a_row_cannot_be_written_into_another_company(self, engine):
        with company_session(engine, COMPANY_A) as session, pytest.raises(CompanyScopeError):
            session.add(Client(name="Sneaky", address="1 Main St", company_id=COMPANY_B))
            session.commit()

    def test_bulk_deletes_stay_inside_the_company(self, engine, two_companies):
        alpha, bravo = two_companies
        for company_id, ids in ((COMPANY_A, alpha), (COMPANY_B, bravo)):
            with company_session(engine, company_id) as session:
                session.add(JobWorkerSchedule(job_id=ids["job_id"], worker_id=ids["worker_id"], date=date.today()))
                session.commit()

        with company_session(engine, COMPANY_A) as session:
            session.exec(delete(JobWorkerSchedule))
            session.commit()

        with allow_all_companies(Session(engine)) as session:
            remaining = session.exec(select(JobWorkerSchedule)).all()
        assert [row.job_id for row in remaining] == [bravo["job_id"]]


class TestEachCompanysOwnDetails:
    def test_distances_are_measured_from_your_own_office(self, client, engine, monkeypatch, two_companies):
        from app.api import estimates as estimates_api
        alpha, bravo = two_companies
        with Session(engine) as session:
            session.get(Company, COMPANY_A).office_address = "1 Alpha Way, Kingston, ON"
            session.commit()
        origins = []
        monkeypatch.setattr(estimates_api, "calculate_distance",
                            lambda origin, address: origins.append(origin) or Decimal("12"))

        for company in (alpha, bravo):
            client.post("/api/estimates/distance-preview", headers=company["manager"], json={"address": "5 Site Rd"})

        # Bravo has set no office address, so it is measured from nowhere, never from Alpha's.
        assert origins == ["1 Alpha Way, Kingston, ON", None]
