"""
Who may do what, for the holes the December 2026 review found.

Each of these was reachable through the API even though the screens never offered it:
a public sign-up that set its own pay rate and roles, a worker raising their own
minimum hours, and inspection photos any logged-in user could upload to, re-caption or
delete - in any file format, including HTML.
"""
import os
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, Session, create_engine, select
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.main import app  # noqa: E402
from app.api import deps  # noqa: E402
from app.api import inspections as inspections_api  # noqa: E402
from app.models import Client, Invoice, Job, PurchaseListItem, Role, User, Worker  # noqa: E402
from app.rate_limit import limiter  # noqa: E402
from app.seed import ROLES  # noqa: E402
from app.services.auth import get_password_hash  # noqa: E402
from tests.helpers import TEST_COMPANY_ID, add_company, company_session  # noqa: E402

PASSWORD = "secret-password"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    add_company(engine)
    with company_session(engine) as session:
        for role in ROLES:
            session.add(Role(**role))
        session.commit()
    return engine


@pytest.fixture
def client(engine):
    def override_get_session():
        with company_session(engine) as session:
            yield session

    app.dependency_overrides[deps.get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def s3_uploads(monkeypatch):
    uploaded = []

    def fake_upload(file_bytes, filename, content_type, *, company_id, prefix="receipts"):
        url = f"https://bucket.s3.us-east-2.amazonaws.com/{prefix}/{filename}"
        uploaded.append(url)
        return url

    monkeypatch.setattr(inspections_api, "upload_file_to_s3", fake_upload)
    monkeypatch.setattr(inspections_api, "delete_file_from_s3", lambda url: None)
    monkeypatch.setattr(inspections_api, "generate_presigned_url", lambda url: url + "?signed")
    return uploaded


def make_user(engine, username, *roles, hourly_rate="30.00"):
    with company_session(engine) as session:
        user = User(username=username, email=f"{username}@example.com", hashed_password=get_password_hash(PASSWORD))
        user.roles = [session.exec(select(Role).where(Role.name == name)).one() for name in roles]
        session.add(user)
        session.commit()
        session.add(Worker(user_id=user.id, name=username, hourly_rate=hourly_rate))
        session.commit()
        return user.id


def worker_id_for(engine, user_id):
    with company_session(engine) as session:
        return session.exec(select(Worker).where(Worker.user_id == user_id)).one().id


def auth(client, username):
    response = client.post("/api/auth/login", data={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def crew(engine, client):
    """A manager, a worker assigned to one job, and a worker who is not."""
    make_user(engine, "manager", "worker", "manager")
    assigned_user = make_user(engine, "assigned", "worker")
    make_user(engine, "outsider", "worker")
    with company_session(engine) as session:
        customer = Client(name="Acme", address="1 Main St", phone_number="613-555-0100")
        session.add(customer)
        session.commit()
        job = Job(title="Boiler", client_id=customer.id)
        other_job = Job(title="Other", client_id=customer.id)
        job.assigned_workers = [session.get(Worker, worker_id_for(engine, assigned_user))]
        session.add_all([job, other_job])
        session.commit()
        job_id, other_job_id = job.id, other_job.id
    return {
        "manager": auth(client, "manager"),
        "assigned": auth(client, "assigned"),
        "outsider": auth(client, "outsider"),
        "job_id": job_id,
        "other_job_id": other_job_id,
    }


class TestRegistration:
    def test_sign_up_cannot_choose_pay_hst_or_roles(self, client, engine):
        response = client.post("/api/auth/register", json={
            "username": "newcomer", "email": "newcomer@example.com", "password": "secret12",
            "name": "Newcomer", "hourly_rate": 500, "charges_hst": True, "is_employee": True,
            "wants_estimator_access": True,
        })

        assert response.status_code == 200, response.text
        assert response.json()["user"]["roles"] == ["worker"]
        with company_session(engine) as session:
            worker = session.get(Worker, response.json()["user"]["worker_id"])
            assert (worker.hourly_rate, worker.charges_hst, worker.is_employee) == (0, False, False)

    def test_a_self_registered_worker_cannot_read_the_client_list(self, client):
        response = client.post("/api/auth/register", json={
            "username": "newcomer", "email": "newcomer@example.com", "password": "secret12",
            "name": "Newcomer", "wants_estimator_access": True,
        })
        token = {"Authorization": f"Bearer {response.json()['access_token']}"}

        assert client.get("/api/clients/", headers=token).status_code == 403


class TestTimesheetUpdate:
    def submit(self, client, crew):
        response = client.post("/api/timesheets/", headers=crew["assigned"], json={
            "job_id": crew["job_id"], "date": "2026-12-01", "hours_worked": "1",
        })
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def test_a_worker_cannot_raise_their_own_minimum_hours(self, client, crew):
        timesheet_id = self.submit(client, crew)

        response = client.put(f"/api/timesheets/{timesheet_id}", headers=crew["assigned"],
                              json={"minimum_hours_override": "24"})

        assert response.status_code == 403
        assert client.get(f"/api/timesheets/{timesheet_id}", headers=crew["assigned"]).json()["minimum_hours_override"] is None

    def test_a_manager_can_still_turn_the_minimum_off(self, client, crew):
        timesheet_id = self.submit(client, crew)

        response = client.put(f"/api/timesheets/{timesheet_id}", headers=crew["manager"],
                              json={"minimum_hours_override": "0"})

        assert response.status_code == 200
        assert response.json()["minimum_hours_override"] == "0.00"

    def test_a_worker_can_still_edit_their_hours(self, client, crew):
        timesheet_id = self.submit(client, crew)

        response = client.put(f"/api/timesheets/{timesheet_id}", headers=crew["assigned"],
                              json={"hours_worked": "6"})

        assert response.status_code == 200

    def test_a_worker_cannot_move_time_onto_a_job_they_are_not_on(self, client, crew):
        timesheet_id = self.submit(client, crew)

        response = client.put(f"/api/timesheets/{timesheet_id}", headers=crew["assigned"],
                              json={"job_id": crew["other_job_id"]})

        assert response.status_code == 403


class TestInspectionPhotos:
    def create_inspection(self, client, crew):
        response = client.post(f"/api/inspections/job/{crew['job_id']}/pre", headers=crew["assigned"], json={
            "date": "2026-12-01", "customer_name": "Acme", "is_company_truck_required": False,
        })
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def upload(self, client, headers, inspection_id, filename="site.png", body=PNG_BYTES, content_type="image/png"):
        return client.post(f"/api/inspections/{inspection_id}/photos", headers=headers,
                           files={"files": (filename, body, content_type)})

    def test_an_assigned_worker_uploads_to_s3(self, client, crew, s3_uploads):
        inspection_id = self.create_inspection(client, crew)

        response = self.upload(client, crew["assigned"], inspection_id)

        assert response.status_code == 200, response.text
        photo = response.json()[0]
        assert photo["image_url"] == s3_uploads[0] + "?signed"
        assert s3_uploads[0].startswith(f"https://bucket.s3.us-east-2.amazonaws.com/inspections/{crew['job_id']}/pre/")

    def test_a_worker_not_on_the_job_cannot_upload(self, client, crew, s3_uploads):
        inspection_id = self.create_inspection(client, crew)

        assert self.upload(client, crew["outsider"], inspection_id).status_code == 403
        assert s3_uploads == []

    @pytest.mark.parametrize("filename,content_type", [
        ("page.html", "text/html"),
        ("page.png", "text/html"),
        ("script.svg", "image/svg+xml"),
    ])
    def test_only_images_are_accepted(self, client, crew, s3_uploads, filename, content_type):
        inspection_id = self.create_inspection(client, crew)

        response = self.upload(client, crew["assigned"], inspection_id, filename, b"<script>x</script>", content_type)

        assert response.status_code == 400
        assert s3_uploads == []

    def test_caption_edit_returns_the_photo(self, client, crew, s3_uploads):
        inspection_id = self.create_inspection(client, crew)
        photo_id = self.upload(client, crew["assigned"], inspection_id).json()[0]["id"]

        response = client.put(f"/api/inspections/photos/{photo_id}", headers=crew["assigned"], json={"caption": "Before"})

        assert response.status_code == 200, response.text
        assert response.json()["caption"] == "Before"

    def test_a_worker_not_on_the_job_cannot_caption_or_delete(self, client, crew, s3_uploads):
        inspection_id = self.create_inspection(client, crew)
        photo_id = self.upload(client, crew["assigned"], inspection_id).json()[0]["id"]

        assert client.put(f"/api/inspections/photos/{photo_id}", headers=crew["outsider"], json={"caption": "x"}).status_code == 403
        assert client.delete(f"/api/inspections/photos/{photo_id}", headers=crew["outsider"]).status_code == 403
        assert client.delete(f"/api/inspections/photos/{photo_id}", headers=crew["manager"]).status_code == 204


    def test_the_server_no_longer_serves_files_from_disk(self, client):
        assert client.get("/uploads/inspections/1/pre/old.jpg").status_code == 404


class TestPurchaseList:
    def test_only_the_person_who_added_an_item_or_a_manager_can_delete_it(self, client, crew):
        item_id = client.post("/api/purchases/", headers=crew["assigned"], json={"name": "Drywall screws"}).json()["id"]

        assert client.delete(f"/api/purchases/{item_id}", headers=crew["outsider"]).status_code == 403
        assert client.delete(f"/api/purchases/{item_id}", headers=crew["assigned"]).status_code == 204


class TestInvoiceNumbers:
    def add_invoice(self, engine, number):
        with company_session(engine) as session:
            job = session.exec(select(Job)).first()
            session.add(Invoice(job_id=job.id, invoice_number=number))
            session.commit()

    def next_number(self, client, crew):
        response = client.post(f"/api/invoices/job/{crew['job_id']}", headers=crew["manager"], json={"allow_overlap": True})
        assert response.status_code == 201, response.text
        return response.json()["invoice_number"]

    def test_a_hand_typed_number_does_not_break_the_sequence(self, client, engine, crew):
        year = date.today().year
        self.add_invoice(engine, f"INV-{year}-0004")
        self.add_invoice(engine, f"INV-{year}-12A")

        assert self.next_number(client, crew) == f"INV-{year}-0005"

    def test_numbers_past_9999_keep_counting(self, client, engine, crew):
        year = date.today().year
        self.add_invoice(engine, f"INV-{year}-9999")
        self.add_invoice(engine, f"INV-{year}-10000")

        assert self.next_number(client, crew) == f"INV-{year}-10001"


class TestRateLimits:
    @pytest.fixture(autouse=True)
    def limits_on(self):
        limiter.reset()
        limiter.enabled = True
        yield
        limiter.enabled = False
        limiter.reset()

    def test_repeated_failed_logins_are_throttled(self, client):
        statuses = [
            client.post("/api/auth/login", data={"username": "nobody", "password": "wrong"}).status_code
            for _ in range(11)
        ]

        assert statuses[:10] == [401] * 10
        assert statuses[10] == 429

    def test_the_limit_follows_the_address_the_proxy_saw(self, client):
        for attempt in range(10):
            client.post("/api/auth/login", data={"username": "nobody", "password": "wrong"},
                        headers={"X-Forwarded-For": f"10.0.0.{attempt}, 203.0.113.9"})

        spoofed = client.post("/api/auth/login", data={"username": "nobody", "password": "wrong"},
                              headers={"X-Forwarded-For": "10.9.9.9, 203.0.113.9"})
        someone_else = client.post("/api/auth/login", data={"username": "nobody", "password": "wrong"},
                                   headers={"X-Forwarded-For": "198.51.100.4"})

        assert spoofed.status_code == 429
        assert someone_else.status_code == 401
