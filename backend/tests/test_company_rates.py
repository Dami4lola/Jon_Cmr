"""
Every money figure uses the signed-in company's rates, not Just Jon's.

The company here has rates that differ from the defaults in every field, so any
endpoint still reading a module constant gives a visibly different number.

  worker:   $30/h, charges HST; one 2-hour timesheet, own vehicle, job 10 km away
  company:  HST 15%, labour $90, Red Seal $120, billed km $2.00, own-vehicle km $1.00,
            3-hour minimum

  pay:      3 h (minimum) x $30 = 90.00, travel 10 x 1.00 = 10.00,
            HST 15% on each = 13.50 + 1.50  ->  115.00
  billing:  3 h x $90 = 270.00, travel 10 x 2.00 = 20.00, subtotal 290.00,
            HST 15% = 43.50  ->  333.50
"""
import os
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.main import app  # noqa: E402
from app.api import deps  # noqa: E402
from app.api import estimates as estimates_api  # noqa: E402
from app.models import Client, Company, Job, Role, Timesheet, User, Worker  # noqa: E402
from app.seed import ROLES  # noqa: E402
from app.services.auth import get_password_hash  # noqa: E402
from tests.helpers import company_session, standard_plan_id  # noqa: E402

PASSWORD = "secret-password"
TODAY = date.today().isoformat()


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(Role(**role) for role in ROLES)
        session.add(Company(
            id=1, name="Pricey Co", slug="pricey", plan_id=standard_plan_id(session),
            hst_rate=Decimal("0.15"), labour_rate=Decimal("90.00"), redseal_rate=Decimal("120.00"),
            billable_km_rate=Decimal("2.00"), km_rate_own_vehicle=Decimal("1.00"), minimum_hours=Decimal("3"),
        ))
        session.commit()
    return engine


@pytest.fixture
def client(engine, monkeypatch):
    def override_get_session():
        with Session(engine) as session:
            yield session

    monkeypatch.setattr(estimates_api, "calculate_distance", lambda origin, address: Decimal("10"))
    app.dependency_overrides[deps.get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def crew(engine, client):
    with company_session(engine) as session:
        roles = {role.name: role for role in session.exec(select(Role)).all()}
        manager = User(username="boss", email="boss@example.com",
                       hashed_password=get_password_hash(PASSWORD), roles=[roles["manager"]])
        worker_user = User(username="sam", email="sam@example.com",
                           hashed_password=get_password_hash(PASSWORD), roles=[roles["worker"]])
        session.add_all([manager, worker_user])
        session.flush()
        worker = Worker(user_id=worker_user.id, name="Sam", hourly_rate=Decimal("30.00"), charges_hst=True)
        customer = Client(name="Acme", address="1 Main St", phone_number="613-555-0100")
        session.add_all([worker, customer])
        session.flush()
        job = Job(title="Boiler", client_id=customer.id, assigned_workers=[worker],
                  calculated_distance_km=Decimal("10"))
        session.add(job)
        session.flush()
        session.add(Timesheet(worker_id=worker.id, job_id=job.id, date=date.today(), hours_worked=Decimal("2")))
        session.commit()
        job_id = job.id
    return {"job_id": job_id, "manager": auth(client, "boss"), "worker": auth(client, "sam")}


def auth(client, username):
    response = client.post("/api/auth/login", data={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


class TestPay:
    def test_payroll_run(self, client, crew):
        response = client.post("/api/payroll/preview-period", headers=crew["manager"],
                               json={"start_date": TODAY, "end_date": TODAY})

        summary = response.json()[0]
        assert Decimal(summary["total_hours"]) == Decimal("3")
        assert Decimal(summary["total_km_cost"]) == Decimal("10.00")
        assert Decimal(summary["labour_hst"]) == Decimal("13.50")
        assert Decimal(summary["grand_total"]) == Decimal("115.00")

    def test_pay_shown_on_the_timesheet(self, client, crew):
        timesheets = client.get("/api/timesheets/", headers=crew["worker"]).json()

        assert Decimal(timesheets[0]["calculated_pay"]) == Decimal("115.00")

    def test_pay_preview_before_submitting(self, client, crew):
        response = client.post("/api/timesheets/calculate", headers=crew["worker"],
                               json={"job_id": crew["job_id"], "date": TODAY, "hours_worked": 2})

        preview = response.json()
        assert Decimal(preview["billable_hours"]) == Decimal("3")
        assert preview["minimum_applied"] is True
        assert Decimal(preview["km_rate"]) == Decimal("1.00")
        assert Decimal(preview["calculated_pay"]) == Decimal("115.00")


class TestBilling:
    def test_invoice(self, client, crew):
        response = client.post(f"/api/invoices/job/{crew['job_id']}", headers=crew["manager"], json={})

        invoice = response.json()
        assert Decimal(invoice["labour_amount"]) == Decimal("270.00")
        assert Decimal(invoice["travel_amount"]) == Decimal("20.00")
        assert Decimal(invoice["hst_amount"]) == Decimal("43.50")
        assert Decimal(invoice["total"]) == Decimal("333.50")

    def test_invoice_preview_reports_the_company_rates(self, client, crew):
        preview = client.get(f"/api/invoices/preview/job/{crew['job_id']}", headers=crew["manager"]).json()

        assert Decimal(preview["labour_rate"]) == Decimal("90.00")
        assert Decimal(preview["redseal_rate"]) == Decimal("120.00")
        assert Decimal(preview["km_rate"]) == Decimal("2.00")
        assert Decimal(preview["total"]) == Decimal("333.50")

    def test_editing_an_invoice_recomputes_hst_at_the_company_rate(self, client, crew):
        invoice = client.post(f"/api/invoices/job/{crew['job_id']}", headers=crew["manager"], json={}).json()

        edited = client.patch(f"/api/invoices/{invoice['id']}", headers=crew["manager"],
                              json={"dump_fee": 10}).json()

        assert Decimal(edited["hst_amount"]) == Decimal("45.00")

    def test_job_financials(self, client, crew):
        detail = client.get(f"/api/financials/jobs/{crew['job_id']}", headers=crew["manager"]).json()
        row = client.get("/api/financials/jobs", headers=crew["manager"]).json()["jobs"][0]

        assert Decimal(detail["subtotal_billable"]) == Decimal("290.00")
        assert Decimal(detail["labour_cost"]) == Decimal("90.00")
        assert Decimal(detail["travel_cost"]) == Decimal("10.00")
        assert Decimal(row["subtotal_billable"]) == Decimal("290.00")


class TestCompanyEndpoint:
    def test_any_signed_in_user_reads_their_companys_rates(self, client, crew):
        company = client.get("/api/company", headers=crew["worker"]).json()

        assert company["slug"] == "pricey"
        assert Decimal(company["hst_rate"]) == Decimal("0.15")
        assert Decimal(company["billable_km_rate"]) == Decimal("2.00")
        assert Decimal(company["labour_rate"]) == Decimal("90.00")


class TestEstimates:
    def test_rate_settings_show_the_company_rates(self, client, crew):
        rates = client.get("/api/estimates/quick-quote-rates", headers=crew["manager"]).json()

        assert Decimal(rates["labour_rate"]) == Decimal("90.00")
        assert Decimal(rates["km_rate"]) == Decimal("2.00")
        assert Decimal(rates["hst_rate"]) == Decimal("0.15")
        assert rates["minimum_hours"] == "3.0"

    def test_estimate_preview_bills_labour_and_hst_at_the_company_rates(self, client, crew):
        response = client.post("/api/estimates/preview", headers=crew["manager"], json={
            "scope_of_work": "Test", "crew_size": 1, "techs_traveling": 1, "dump_fee": 0,
            "permits_fee": 0, "admin_fee": 0, "redseal_techs": 0, "redseal_rate": 120,
            "include_admin_fee": False, "include_hst": True, "equipment_rows": [], "material_rows": [],
            "tasks": [{"phase": "build", "description": "Build", "hours": 10,
                       "uses_heavy_equipment": False, "uses_redseal": False, "sort_order": 0}],
        })

        amounts = response.json()
        assert Decimal(amounts["labour_amount"]) == Decimal("900.00")
        assert Decimal(amounts["hst_amount"]) == Decimal("135.00")

    def test_public_quick_quote(self, client, crew):
        quote = client.post("/api/estimates/quick-quote",
                            json={"job_type": "general", "area_sqft": 1, "address": "1 Main St"}).json()

        assert quote["estimated_hours"] == "3.0"
        assert Decimal(quote["labour_amount"]) == Decimal("270.00")
        assert Decimal(quote["travel_amount"]) == Decimal("20.00")
