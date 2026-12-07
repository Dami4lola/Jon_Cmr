"""
Sign-in sessions: refresh token rotation, the idle limit, password resets and the
upgrade of old password hashes.

The app sends its last-activity time with every refresh. The server allows the timeout
plus a few minutes of slack, after which the session is over.
"""
import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from passlib.context import CryptContext
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

from app.main import app  # noqa: E402
from app.api import auth as auth_api  # noqa: E402
from app.api import deps  # noqa: E402
from app.config import settings  # noqa: E402
from app.models import Company, PasswordResetToken, RefreshToken, Role, User  # noqa: E402
from app.seed import ROLES  # noqa: E402
from app.services.auth import get_password_hash, token_hash  # noqa: E402
from tests.helpers import TEST_COMPANY_ID, add_company, company_session  # noqa: E402

PASSWORD = "secret-password"


@pytest.fixture
def engine():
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
    return engine


@pytest.fixture
def client(engine):
    def override_get_session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[deps.get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


def sign_in(client, username="sam", password=PASSWORD):
    response = client.post("/api/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def refresh(client, refresh_token, idle_for: timedelta | None = timedelta(0)):
    body = {"refresh_token": refresh_token}
    if idle_for is not None:
        body["last_activity_at"] = (datetime.now(timezone.utc) - idle_for).isoformat()
    return client.post("/api/auth/refresh", json=body)


def change_token_row(engine, raw_token, **fields):
    with company_session(engine) as session:
        row = session.exec(select(RefreshToken).where(RefreshToken.token_hash == token_hash(raw_token))).one()
        for name, value in fields.items():
            setattr(row, name, value)
        session.add(row)
        session.commit()


def change_user(engine, **fields):
    with company_session(engine) as session:
        user = session.exec(select(User).where(User.username == "sam")).one()
        for name, value in fields.items():
            setattr(user, name, value)
        session.add(user)
        session.commit()


class TestIdleRefresh:
    def test_recent_activity_keeps_the_session(self, client):
        response = refresh(client, sign_in(client)["refresh_token"], timedelta(minutes=10))

        assert response.status_code == 200
        assert response.json()["access_token"]

    def test_idle_past_the_timeout_and_slack_is_signed_out(self, client):
        idle = timedelta(minutes=settings.IDLE_TIMEOUT_MINUTES + 6)

        response = refresh(client, sign_in(client)["refresh_token"], idle)

        assert response.status_code == 401
        assert response.json()["detail"] == "Signed out after a period of inactivity"

    def test_the_warning_countdown_fits_inside_the_slack(self, client):
        idle = timedelta(minutes=settings.IDLE_TIMEOUT_MINUTES + 1)

        assert refresh(client, sign_in(client)["refresh_token"], idle).status_code == 200

    def test_a_time_in_the_future_counts_as_now(self, client):
        assert refresh(client, sign_in(client)["refresh_token"], -timedelta(hours=5)).status_code == 200

    def test_without_an_activity_time_the_last_one_reported_counts(self, client, engine):
        tokens = sign_in(client)
        change_token_row(engine, tokens["refresh_token"], last_activity_at=datetime.utcnow() - timedelta(hours=1))

        assert refresh(client, tokens["refresh_token"], idle_for=None).status_code == 401


class TestRotation:
    def test_each_refresh_hands_out_a_new_refresh_token_that_works(self, client):
        first = sign_in(client)["refresh_token"]

        second = refresh(client, first).json()["refresh_token"]

        assert second != first
        assert refresh(client, second).status_code == 200

    def test_a_retry_with_the_old_token_after_a_lost_response_still_works(self, client):
        first = sign_in(client)["refresh_token"]
        refresh(client, first)

        assert refresh(client, first).status_code == 200

    def test_reusing_an_old_token_after_the_grace_window_ends_the_whole_session(self, client, engine):
        first = sign_in(client)["refresh_token"]
        second = refresh(client, first).json()["refresh_token"]
        change_token_row(engine, first, replaced_at=datetime.utcnow() - timedelta(minutes=3))

        assert refresh(client, first).status_code == 401
        assert refresh(client, second).status_code == 401

    def test_a_session_ends_after_its_seven_days_however_often_it_refreshed(self, client, engine):
        first = sign_in(client)["refresh_token"]
        second = refresh(client, first).json()["refresh_token"]
        change_token_row(engine, second, expires_at=datetime.utcnow() - timedelta(seconds=1))

        assert refresh(client, second).status_code == 401

    def test_refreshed_tokens_keep_the_original_expiry(self, client, engine):
        first = sign_in(client)["refresh_token"]
        second = refresh(client, first).json()["refresh_token"]

        with company_session(engine) as session:
            rows = session.exec(select(RefreshToken).order_by(RefreshToken.id)).all()

        assert rows[0].expires_at == rows[1].expires_at
        assert rows[1].token_hash == token_hash(second)

    def test_only_a_hash_of_the_token_is_stored(self, client, engine):
        raw = sign_in(client)["refresh_token"]

        with company_session(engine) as session:
            stored = session.exec(select(RefreshToken.token_hash)).all()

        assert raw not in stored
        assert stored == [token_hash(raw)]

    def test_a_made_up_token_is_refused(self, client):
        assert refresh(client, "not-a-token").status_code == 401


class TestWhoMaySignIn:
    def test_a_disabled_person_cannot_refresh(self, client, engine):
        tokens = sign_in(client)
        change_user(engine, is_active=False)

        assert refresh(client, tokens["refresh_token"]).status_code == 401

    def test_a_suspended_company_cannot_refresh_or_sign_in(self, client, engine):
        tokens = sign_in(client)
        with Session(engine) as session:
            session.get(Company, TEST_COMPANY_ID).status = "suspended"
            session.commit()

        assert refresh(client, tokens["refresh_token"]).status_code == 401
        assert client.post("/api/auth/login", data={"username": "sam", "password": PASSWORD}).status_code == 403

    def test_a_token_without_a_company_is_refused(self, client):
        old_style = jwt.encode(
            {"sub": "1", "type": "access", "exp": datetime.utcnow() + timedelta(minutes=5)},
            settings.SECRET_KEY, algorithm=settings.ALGORITHM,
        )

        response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_style}"})

        assert response.status_code == 401

    def test_a_wrong_password_is_refused(self, client):
        assert client.post("/api/auth/login", data={"username": "sam", "password": "nope"}).status_code == 401


class TestPasswordHashes:
    def test_an_old_bcrypt_password_still_signs_in_and_is_upgraded(self, client, engine):
        change_user(engine, hashed_password=CryptContext(schemes=["bcrypt"]).hash(PASSWORD))

        sign_in(client)

        with company_session(engine) as session:
            stored = session.exec(select(User.hashed_password).where(User.username == "sam")).one()
        assert stored.startswith("$argon2id$")
        sign_in(client)


class TestPasswordReset:
    @pytest.fixture
    def emailed(self, monkeypatch):
        sent = []
        monkeypatch.setattr(auth_api, "send_password_reset_email", lambda email, token, company_name: sent.append(token))
        return sent

    def request_reset(self, client, emailed) -> str:
        assert client.post("/api/auth/forgot-password", json={"email": "sam@example.com"}).status_code == 200
        return emailed[-1]

    def reset(self, client, token, password="new-password-1"):
        return client.post("/api/auth/reset-password", json={"token": token, "new_password": password})

    def test_the_link_sets_a_new_password(self, client, emailed):
        token = self.request_reset(client, emailed)

        assert self.reset(client, token).status_code == 200
        sign_in(client, password="new-password-1")

    def test_the_link_works_only_once(self, client, emailed):
        token = self.request_reset(client, emailed)
        self.reset(client, token)

        assert self.reset(client, token, "another-password").status_code == 400

    def test_an_expired_link_is_refused(self, client, engine, emailed):
        token = self.request_reset(client, emailed)
        with company_session(engine) as session:
            row = session.exec(select(PasswordResetToken)).one()
            row.expires_at = datetime.utcnow() - timedelta(seconds=1)
            session.add(row)
            session.commit()

        assert self.reset(client, token).status_code == 400

    def test_resetting_signs_the_person_out_everywhere(self, client, emailed):
        tokens = sign_in(client)

        self.reset(client, self.request_reset(client, emailed))

        assert refresh(client, tokens["refresh_token"]).status_code == 401

    def test_an_unknown_email_gets_the_same_answer_and_no_link(self, client, emailed):
        response = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})

        assert response.status_code == 200
        assert emailed == []


def test_sign_up_returns_a_refresh_token_that_works(client):
    response = client.post("/api/auth/register", json={
        "username": "newbie", "email": "newbie@example.com", "password": "secret12", "name": "Newbie",
    })

    assert response.status_code == 200, response.text
    assert refresh(client, response.json()["refresh_token"]).status_code == 200


def test_the_app_learns_the_timeout_from_the_server(client):
    access = sign_in(client)["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access}"}).json()

    assert me["idle_timeout_minutes"] == settings.IDLE_TIMEOUT_MINUTES
    assert me["idle_warning_minutes"] == settings.IDLE_WARNING_MINUTES
