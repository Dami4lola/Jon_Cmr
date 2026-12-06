"""
Authentication service - JWT token handling and password hashing
"""
import hashlib
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Any
from jose import jwt, JWTError
from passlib.context import CryptContext

from ..config import settings

# New passwords are hashed with argon2id. bcrypt hashes from before still verify, and
# are replaced with argon2id the next time that person signs in.
pwd_context = CryptContext(schemes=["argon2", "bcrypt"], deprecated="auto")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash"""
    return pwd_context.verify(plain_password, hashed_password)


def verify_and_upgrade_password(plain_password: str, hashed_password: str) -> tuple[bool, str | None]:
    """Whether the password matches, and a fresh hash to store if the old one uses an outdated scheme."""
    return pwd_context.verify_and_update(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Hash a password"""
    return pwd_context.hash(password)


def create_access_token(user_id: int, company_id: int, username: str) -> str:
    """A short-lived token naming the user and the company every query is limited to."""
    expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    claims = {"sub": str(user_id), "company_id": company_id, "username": username, "exp": expire, "type": "access"}
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(user_id: int, company_id: int, expires_at: datetime) -> str:
    """
    A refresh token. It is only accepted while its hash is stored in refresh_token, so
    it can be revoked; the company claim lets the server find that row under the
    company's row-level security.
    """
    claims = {"sub": str(user_id), "company_id": company_id, "jti": str(uuid.uuid4()), "exp": expires_at, "type": "refresh"}
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> dict[str, Any] | None:
    """Decode and validate a JWT token"""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload
    except JWTError:
        return None


def new_reset_token() -> str:
    """A random password reset token for an email link."""
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    """What is stored in place of a token, so a copy of the database can't be used to sign in."""
    return hashlib.sha256(token.encode()).hexdigest()
