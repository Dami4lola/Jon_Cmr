"""
Sign-in sessions: refresh token rotation, the idle limit, and password reset links.

A session is a family of refresh tokens. Each refresh replaces the presented token with
a new one in the same family and keeps the family's original expiry, so a session lasts
at most REFRESH_TOKEN_EXPIRE_DAYS however often it refreshes.

Presenting a token that was already replaced means either a lost response on weak
signal (the phone retries with the token it still has) or a copied token. Within
REFRESH_GRACE it is treated as the first and gets a new token; after that the whole
family is revoked, which signs out both the owner and whoever copied it.

Every function here expects a session already scoped to the right company.
"""
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from ..config import settings
from ..models import Company, PasswordResetToken, RefreshToken, User
from .auth import create_access_token, create_refresh_token, new_reset_token, token_hash

REFRESH_GRACE = timedelta(minutes=2)
# The app signs out at IDLE_TIMEOUT_MINUTES; the server allows a few minutes more for
# the warning countdown and clock drift before it refuses a refresh.
IDLE_SLACK = timedelta(minutes=5)


class SessionRefused(Exception):
    """The refresh token can't continue this session; the person must sign in again."""


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str


def _utc_naive(moment: datetime) -> datetime:
    if moment.tzinfo is None:
        return moment
    return moment.astimezone(timezone.utc).replace(tzinfo=None)


def _add_refresh_token(session: Session, user: User, family_id: str, expires_at: datetime, last_activity_at: datetime) -> tuple[str, RefreshToken]:
    raw = create_refresh_token(user.id, user.company_id, expires_at)
    row = RefreshToken(
        user_id=user.id,
        token_hash=token_hash(raw),
        family_id=family_id,
        expires_at=expires_at,
        last_activity_at=last_activity_at,
    )
    session.add(row)
    session.flush()
    return raw, row


def start_session(session: Session, user: User) -> IssuedTokens:
    """Tokens for someone who has just signed in. Commits."""
    now = datetime.utcnow()
    expires_at = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    raw, _ = _add_refresh_token(session, user, str(uuid.uuid4()), expires_at, now)
    session.commit()
    return IssuedTokens(create_access_token(user.id, user.company_id, user.username), raw)


def _last_activity(row: RefreshToken, reported: datetime | None, now: datetime) -> datetime:
    # The app knows when the person last tapped or typed; a refresh only means a
    # request was made. A time in the future counts as now.
    if reported is None:
        return row.last_activity_at
    return min(_utc_naive(reported), now)


def _idle_too_long(last_activity_at: datetime, now: datetime) -> bool:
    return now - last_activity_at > timedelta(minutes=settings.IDLE_TIMEOUT_MINUTES) + IDLE_SLACK


def _revoke_family(session: Session, family_id: str, now: datetime) -> None:
    for row in session.exec(select(RefreshToken).where(RefreshToken.family_id == family_id)):
        row.revoked_at = row.revoked_at or now
        session.add(row)


def refresh_session(session: Session, raw_token: str, reported_activity: datetime | None) -> IssuedTokens:
    """Replaces a refresh token with a new one. Commits. Raises SessionRefused."""
    row = session.exec(select(RefreshToken).where(RefreshToken.token_hash == token_hash(raw_token))).first()
    if row is None or row.revoked_at is not None:
        raise SessionRefused("Invalid refresh token")

    now = datetime.utcnow()
    if row.expires_at <= now:
        raise SessionRefused("Your session has expired")
    if row.replaced_at is not None and now - row.replaced_at > REFRESH_GRACE:
        _revoke_family(session, row.family_id, now)
        session.commit()
        raise SessionRefused("Invalid refresh token")

    last_activity_at = _last_activity(row, reported_activity, now)
    if _idle_too_long(last_activity_at, now):
        raise SessionRefused("Signed out after a period of inactivity")

    user = session.get(User, row.user_id)
    company = session.get(Company, row.company_id)
    if user is None or not user.is_active or company is None or not company.is_active:
        raise SessionRefused("User not found or inactive")

    raw, new_row = _add_refresh_token(session, user, row.family_id, row.expires_at, last_activity_at)
    if row.replaced_at is None:
        row.replaced_at = now
        row.replaced_by_id = new_row.id
        session.add(row)
    session.commit()
    return IssuedTokens(create_access_token(user.id, user.company_id, user.username), raw)


def end_all_sessions(session: Session, user_id: int) -> None:
    """Revokes every refresh token the person holds, on every device. Doesn't commit."""
    now = datetime.utcnow()
    for row in session.exec(select(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))):
        row.revoked_at = now
        session.add(row)


def issue_password_reset(session: Session, user_id: int) -> str:
    """A single-use reset token for an email link; only its hash is stored. Commits."""
    raw = new_reset_token()
    session.add(PasswordResetToken(
        user_id=user_id,
        token_hash=token_hash(raw),
        expires_at=datetime.utcnow() + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES),
    ))
    session.commit()
    return raw
