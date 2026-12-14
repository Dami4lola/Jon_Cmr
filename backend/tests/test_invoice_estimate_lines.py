"""
Invoices carry the estimate's charge lines (scaffolding, tooling, heavy equipment,
rental, fuel, permit, engineering) and the Red Seal share of labour, and print in the
same Full, Customer and Detailed copies as estimates.

These are part of the invoice_templates feature. The company here has it through an
override, as Just Jon does; TestWithoutTheFeature covers a company that doesn't.

Runs through a TestClient on in-memory SQLite, like test_invoice_periods.py, so the
period filter and the stored columns are exercised for real. The fixture is duplicated
from there rather than shared, matching how this repo does it.
"""
import datetime as dt
from decimal import Decimal, ROUND_HALF_UP

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine, select
from sqlalchemy.pool import StaticPool

from app.models import Client, Estimate, Job, Timesheet, User, Worker
from app.models.invoice import ESTIMATE_CHARGE_FIELDS
from app.models.plan import INVOICE_TEMPLATES_FEATURE
from tests.helpers import TEST_COMPANY_ID, add_company, company_session, give_feature

ESTIMATE_FIGURES = {
    "scaffolding_amount": Decimal("500.00"),
    "tooling_amount": Decimal("0.00"),
    "heavy_equipment_amount": Decimal("240.00"),
    "rental_amount": Decimal("200.00"),
    "fuel_amount": Decimal("0.00"),
    "permits_fee": Decimal("100.00"),
    "engineering_fee": Decimal("0.00"),
}


@pytest.fixture
def engine():
    import os
    os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    add_company(engine)
    give_feature(engine, INVOICE_TEMPLATES_FEATURE)
    return engine


@pytest.fixture
def client(engine):
    from app.main import app
    from app.api import deps

    def override_get_session():
        with Session(engine) as s:
            yield s

    class FakeManager:
        id = 1
        is_active = True
        company_id = TEST_COMPANY_ID
        is_manager = True
        is_admin = True
        can_use_estimator = True

    app.dependency_overrides[deps.get_session] = override_get_session
    app.dependency_overrides[deps.get_current_user] = lambda: FakeManager()

    yield TestClient(app)

    app.dependency_overrides.clear()


@pytest.fixture
def job_id(engine):
    """
    A job converted from an estimate: an ordinary 8-hour day in January and a Red Seal
    8-hour day in February.
    """
    with company_session(engine) as session:
        customer = Client(name="Acme", phone_number="555-0100", address="1 Main St")
        user = User(username="sam", email="sam@example.com", hashed_password="x")
        session.add(customer)
        session.add(user)
        session.commit()

        job = Job(client_id=customer.id, title="Deck rebuild", calculated_distance_km=Decimal("50.00"))
        worker = Worker(user_id=user.id, name="Sam", hourly_rate=Decimal("45.00"))
        session.add(job)
        session.add(worker)
        session.commit()

        session.add(Estimate(estimate_number="EST-2026-0001", job_id=job.id, client_id=customer.id, **ESTIMATE_FIGURES))
        for day, is_redseal in ((dt.date(2026, 1, 10), False), (dt.date(2026, 2, 10), True)):
            session.add(Timesheet(
                worker_id=worker.id,
                job_id=job.id,
                date=day,
                hours_worked=Decimal("8.00"),
                is_redseal=is_redseal,
            ))
        session.commit()
        return job.id


JANUARY = {"period_start": "2026-01-01", "period_end": "2026-01-31"}
FEBRUARY = {"period_start": "2026-02-01", "period_end": "2026-02-28"}


def money(value) -> Decimal:
    return Decimal(str(value))


def hst_on(subtotal: Decimal) -> Decimal:
    return (subtotal * Decimal("0.13")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class TestSubtotal:
    def test_the_estimate_lines_add_to_the_subtotal_and_the_hst(self, client, job_id):
        plain = client.post(f"/api/invoices/job/{job_id}", json=JANUARY).json()
        client.delete(f"/api/invoices/{plain['id']}")

        response = client.post(
            f"/api/invoices/job/{job_id}",
            json={**JANUARY, "scaffolding_amount": "500.00", "fuel_amount": "50.00", "permits_fee": "25.00"},
        )

        assert response.status_code == 201
        invoice = response.json()
        assert money(invoice["scaffolding_amount"]) == Decimal("500.00")
        assert money(invoice["subtotal"]) == money(plain["subtotal"]) + Decimal("575.00")
        assert money(invoice["hst_amount"]) == hst_on(money(invoice["subtotal"]))
        assert money(invoice["total"]) == money(invoice["subtotal"]) + money(invoice["hst_amount"])

    def test_an_invoice_without_the_lines_bills_what_it_did_before(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=JANUARY).json()

        assert all(money(invoice[field]) == 0 for field in ESTIMATE_CHARGE_FIELDS)
        assert money(invoice["subtotal"]) == (
            money(invoice["labour_amount"]) + money(invoice["travel_amount"])
            + money(invoice["materials_amount"]) + money(invoice["inventory_materials"])
        )

    def test_a_negative_line_is_refused(self, client, job_id):
        response = client.post(f"/api/invoices/job/{job_id}", json={**JANUARY, "rental_amount": "-10"})

        assert response.status_code == 422

    def test_editing_a_line_recalculates_the_totals(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=JANUARY).json()

        updated = client.patch(f"/api/invoices/{invoice['id']}", json={"rental_amount": "100.00"}).json()

        assert money(updated["subtotal"]) == money(invoice["subtotal"]) + Decimal("100.00")
        assert money(updated["hst_amount"]) == hst_on(money(updated["subtotal"]))


class TestRedSealShare:
    def test_red_seal_hours_are_part_of_labour_and_not_added_again(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        assert money(invoice["redseal_amount"]) == Decimal("800.00")
        assert money(invoice["labour_amount"]) == Decimal("800.00")
        assert money(invoice["subtotal"]) == (
            money(invoice["labour_amount"]) + money(invoice["travel_amount"])
            + money(invoice["materials_amount"]) + money(invoice["inventory_materials"])
        )

    def test_an_ordinary_day_has_no_red_seal_share(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=JANUARY).json()

        assert money(invoice["redseal_amount"]) == 0

    def test_the_share_never_exceeds_an_overridden_labour_figure(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json={**FEBRUARY, "labour_amount": "500.00"}).json()

        assert money(invoice["redseal_amount"]) == Decimal("500.00")

    def test_lowering_labour_later_lowers_the_share_with_it(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        updated = client.patch(f"/api/invoices/{invoice['id']}", json={"labour_amount": "300.00"}).json()

        assert money(updated["redseal_amount"]) == Decimal("300.00")


class TestPreview:
    def test_the_first_invoice_starts_from_the_estimate_figures(self, client, job_id):
        preview = client.get(f"/api/invoices/preview/job/{job_id}", params=JANUARY).json()

        expected = {field: value for field, value in ESTIMATE_FIGURES.items()}
        assert {k: money(v) for k, v in preview["suggested_charges"].items()} == expected
        assert {k: money(v) for k, v in preview["estimate_charges"].items()} == expected

    def test_later_invoices_start_at_zero_so_the_estimate_is_not_billed_twice(self, client, job_id):
        client.post(f"/api/invoices/job/{job_id}", json=JANUARY)

        preview = client.get(f"/api/invoices/preview/job/{job_id}", params=FEBRUARY).json()

        assert all(money(v) == 0 for v in preview["suggested_charges"].values())
        assert money(preview["estimate_charges"]["scaffolding_amount"]) == Decimal("500.00")

    def test_preview_shows_the_red_seal_share(self, client, job_id):
        preview = client.get(f"/api/invoices/preview/job/{job_id}", params=FEBRUARY).json()

        assert money(preview["redseal_amount"]) == Decimal("800.00")


class TestFinancials:
    def test_the_estimate_lines_count_as_extra_fees(self, client, job_id):
        client.post(f"/api/invoices/job/{job_id}", json={**JANUARY, "dump_fee": "10.00", "rental_amount": "200.00"})

        financials = client.get(f"/api/financials/jobs/{job_id}").json()

        assert money(financials["invoice_extra_fees"]) == Decimal("210.00")


class TestPdfDownload:
    @pytest.mark.parametrize("version, suffix", [
        ("full", ""), ("customer", "_Customer"), ("detailed", "_Detailed"),
    ])
    def test_each_copy_downloads(self, client, job_id, version, suffix):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        response = client.get(f"/api/invoices/{invoice['id']}/pdf", params={"version": version})

        assert response.status_code == 200
        assert response.content.startswith(b"%PDF")
        assert f'Invoice_{invoice["invoice_number"]}{suffix}.pdf' in response.headers["content-disposition"]

    def test_no_version_is_the_full_copy(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        response = client.get(f"/api/invoices/{invoice['id']}/pdf")

        assert response.status_code == 200
        assert f'Invoice_{invoice["invoice_number"]}.pdf' in response.headers["content-disposition"]

    def test_an_unknown_version_is_refused(self, client, job_id):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        response = client.get(f"/api/invoices/{invoice['id']}/pdf", params={"version": "fancy"})

        assert response.status_code == 422


@pytest.fixture
def without_the_feature(engine):
    """Turns the feature off for the test company, as for any company not on it."""
    from app.models.plan import CompanyFeatureOverride

    with company_session(engine) as session:
        override = session.exec(select(CompanyFeatureOverride)).one()
        override.enabled = False
        session.add(override)
        session.commit()


class TestWithoutTheFeature:
    def test_every_copy_asked_for_is_the_classic_invoice(self, client, job_id, without_the_feature):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        for version in ("full", "customer", "detailed"):
            response = client.get(f"/api/invoices/{invoice['id']}/pdf", params={"version": version})
            assert response.status_code == 200
            assert f'Invoice_{invoice["invoice_number"]}.pdf"' in response.headers["content-disposition"]

    def test_the_classic_layout_is_what_prints(self, client, job_id, without_the_feature, monkeypatch):
        from app.api import invoices

        printed = []
        monkeypatch.setattr(invoices, "generate_classic_invoice_pdf", lambda *args: printed.append("classic") or b"%PDF")
        monkeypatch.setattr(invoices, "generate_invoice_pdf", lambda *args, **kwargs: printed.append("new") or b"%PDF")
        invoice = client.post(f"/api/invoices/job/{job_id}", json=FEBRUARY).json()

        client.get(f"/api/invoices/{invoice['id']}/pdf", params={"version": "detailed"})

        assert printed == ["classic"]

    def test_the_estimate_lines_are_refused(self, client, job_id, without_the_feature):
        response = client.post(f"/api/invoices/job/{job_id}", json={**JANUARY, "scaffolding_amount": "500.00"})

        assert response.status_code == 403

    def test_editing_in_an_estimate_line_is_refused(self, client, job_id, without_the_feature):
        invoice = client.post(f"/api/invoices/job/{job_id}", json=JANUARY).json()

        response = client.patch(f"/api/invoices/{invoice['id']}", json={"rental_amount": "100.00"})

        assert response.status_code == 403

    def test_an_invoice_without_the_lines_is_still_made(self, client, job_id, without_the_feature):
        response = client.post(f"/api/invoices/job/{job_id}", json=JANUARY)

        assert response.status_code == 201

    def test_the_preview_suggests_nothing_from_the_estimate(self, client, job_id, without_the_feature):
        preview = client.get(f"/api/invoices/preview/job/{job_id}", params=JANUARY).json()

        assert preview["estimate_charges"] is None
        assert all(money(v) == 0 for v in preview["suggested_charges"].values())
