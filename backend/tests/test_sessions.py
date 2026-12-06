"""
Refreshing a session is refused once the person has been idle past the timeout.

The app sends its last-activity time with every refresh. The server allows the
timeout plus a few minutes of slack, so a stolen refresh token that sits unused dies
with the session instead of living for the full refresh lifetime.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.main import app  # noqa: E402
from app.api import deps  # noqa: E402
from app.config import settings  # noqa: E402
from app.models import Role, User  # noqa: E402
from app.seed import ROLES  # noqa: E402
from app.services.auth import get_password_hash  # noqa: E402
from tests.helpers import add_company, company_session  # noqa: E402

PASSWORD = "secret-password"


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    add_company(engine)
    with company_session(engine) as session:
        session.add_all(Role(**role) for role in ROLES)
        session.flush()
        worker_role = session.exec(select(Role).where(Role.name == "worker")).one()
        session.add(User(username="sam", email="sam@example.com",
                         hashed_password=get_password_hash(PASSWORD), roles=[worker_role]))
        session.commit()

    def override_get_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[deps.get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def tokens(client):
    response = client.post("/api/auth/login", data={"username": "sam", "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()


def refresh(client, refresh_token, idle_for: timedelta | None):
    body = {"refresh_token": refresh_token}
    if idle_for is not None:
        body["last_activity_at"] = (datetime.now(timezone.utc) - idle_for).isoformat()
    return client.post("/api/auth/refresh", json=body)


class TestIdleRefresh:
    def test_recent_activity_keeps_the_session(self, client):
        response = refresh(client, tokens(client)["refresh_token"], timedelta(minutes=10))

        assert response.status_code == 200
        assert response.json()["access_token"]

    def test_idle_past_the_timeout_and_slack_is_signed_out(self, client):
        idle = timedelta(minutes=settings.IDLE_TIMEOUT_MINUTES + 6)

        response = refresh(client, tokens(client)["refresh_token"], idle)

        assert response.status_code == 401

    def test_the_warning_countdown_fits_inside_the_slack(self, client):
        idle = timedelta(minutes=settings.IDLE_TIMEOUT_MINUTES + 1)

        assert refresh(client, tokens(client)["refresh_token"], idle).status_code == 200

    def test_a_time_in_the_future_counts_as_now(self, client):
        assert refresh(client, tokens(client)["refresh_token"], -timedelta(hours=5)).status_code == 200

    def test_an_app_that_sends_no_activity_time_still_refreshes(self, client):
        assert refresh(client, tokens(client)["refresh_token"], None).status_code == 200


def test_the_app_learns_the_timeout_from_the_server(client):
    access = tokens(client)["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"}).json()

    assert me["idle_timeout_minutes"] == settings.IDLE_TIMEOUT_MINUTES
    assert me["idle_warning_minutes"] == settings.IDLE_WARNING_MINUTES
