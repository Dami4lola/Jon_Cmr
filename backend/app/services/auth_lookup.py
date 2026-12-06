"""
The lookups that have to cross companies because nobody is signed in yet.

On Postgres the app connects as app_user, and row-level security hides every company's
rows until the company is known, so these go through the SECURITY DEFINER functions
that migration 0102 created. Each returns only the columns its question needs. SQLite
(local dev and tests) has no row-level security and runs the same query directly.
"""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlmodel import Session, select

from ..models import ACTIVE_COMPANY_STATUSES, Company, PasswordResetToken, User


@dataclass(frozen=True)
class LoginCandidate:
    user_id: int
    company_id: int
    hashed_password: str
    user_is_active: bool
    company_status: str


@dataclass(frozen=True)
class AccountByEmail:
    user_id: int
    company_id: int
    user_is_active: bool


@dataclass(frozen=True)
class ResetTokenRecord:
    token_id: int
    user_id: int
    company_id: int
    expires_at: datetime
    used_at: datetime | None


def _on_postgres(session: Session) -> bool:
    return session.get_bind().dialect.name == "postgresql"


def find_login(session: Session, username: str) -> LoginCandidate | None:
    if _on_postgres(session):
        row = session.execute(text("SELECT * FROM auth_login_lookup(:username)"), {"username": username}).first()
        return LoginCandidate(*row) if row else None
    statement = (
        select(User.id, User.company_id, User.hashed_password, User.is_active, Company.status)
        .join(Company, Company.id == User.company_id)
        .where(User.username == username)
        .execution_options(all_companies=True)
    )
    row = session.exec(statement).first()
    return LoginCandidate(*row) if row else None


def find_account_by_email(session: Session, email: str) -> AccountByEmail | None:
    if _on_postgres(session):
        row = session.execute(text("SELECT * FROM auth_reset_request_lookup(:email)"), {"email": email}).first()
        return AccountByEmail(*row) if row else None
    statement = (
        select(User.id, User.company_id, User.is_active)
        .where(User.email == email)
        .execution_options(all_companies=True)
    )
    row = session.exec(statement).first()
    return AccountByEmail(*row) if row else None


def find_reset_token(session: Session, hashed_token: str) -> ResetTokenRecord | None:
    if _on_postgres(session):
        row = session.execute(text("SELECT * FROM auth_reset_token_lookup(:hash)"), {"hash": hashed_token}).first()
        return ResetTokenRecord(*row) if row else None
    statement = (
        select(PasswordResetToken.id, PasswordResetToken.user_id, PasswordResetToken.company_id,
               PasswordResetToken.expires_at, PasswordResetToken.used_at)
        .where(PasswordResetToken.token_hash == hashed_token)
        .execution_options(all_companies=True)
    )
    row = session.exec(statement).first()
    return ResetTokenRecord(*row) if row else None


def active_company_ids(session: Session) -> list[int]:
    """Companies whose people can sign in and whose background jobs run, in id order."""
    if _on_postgres(session):
        return list(session.execute(text("SELECT * FROM active_company_ids()")).scalars())
    statement = select(Company.id).where(Company.status.in_(ACTIVE_COMPANY_STATUSES)).order_by(Company.id)
    return list(session.exec(statement).all())
