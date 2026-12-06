"""
Refresh and password-reset tokens. Only a SHA-256 hash of each token is stored, so a
copy of the database can't be used to sign in.
"""
from datetime import datetime

from sqlmodel import SQLModel, Field

from .company import CompanyOwned


class RefreshToken(CompanyOwned, table=True):
    """
    One refresh token in a chain. Each refresh replaces the token with a new one in the
    same family; presenting a replaced token again after the grace window revokes the
    whole family, because only a copied token gets used twice.
    """
    __tablename__ = "refresh_token"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    token_hash: str = Field(unique=True, index=True, max_length=64)
    family_id: str = Field(index=True, max_length=36)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    expires_at: datetime
    last_activity_at: datetime = Field(default_factory=datetime.utcnow)
    replaced_at: datetime | None = None
    replaced_by_id: int | None = Field(default=None, foreign_key="refresh_token.id")
    revoked_at: datetime | None = None


class PasswordResetToken(CompanyOwned, table=True):
    """A single-use password reset link."""
    __tablename__ = "password_reset_token"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    token_hash: str = Field(unique=True, index=True, max_length=64)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    expires_at: datetime
    used_at: datetime | None = None
