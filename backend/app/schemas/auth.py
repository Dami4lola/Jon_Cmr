"""
Authentication schemas
"""
from pydantic import BaseModel, EmailStr, Field
from datetime import datetime
from typing import List


class Token(BaseModel):
    """JWT token response"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class TokenData(BaseModel):
    """Data extracted from JWT token"""
    user_id: int | None = None
    username: str | None = None


class LoginRequest(BaseModel):
    """Login request body"""
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class RegisterRequest(BaseModel):
    """Registration request body"""
    username: str = Field(..., min_length=3, max_length=50)
    email: EmailStr
    password: str = Field(..., min_length=6)
    name: str = Field(..., min_length=1, max_length=100)

    # Pay rate, HST status and roles are set by a manager or admin after sign-up.
    # Unknown fields are ignored, so an older client that still sends them cannot set them.


class ForgotPasswordRequest(BaseModel):
    """Forgot password request"""
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Reset password request"""
    token: str
    new_password: str = Field(..., min_length=6)


class ChangePasswordRequest(BaseModel):
    """Change password request (authenticated)"""
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=6)


class MessageResponse(BaseModel):
    """Generic message response"""
    message: str


class UserResponse(BaseModel):
    """User response (safe to expose)"""
    id: int
    username: str
    email: str
    is_active: bool
    roles: List[str]
    created_at: datetime

    # Worker info if exists
    worker_id: int | None = None
    worker_name: str | None = None

    # How long the app may sit idle before signing out, so the client and server agree.
    idle_timeout_minutes: int = 30
    idle_warning_minutes: int = 5

    # The company's enabled feature codes. The app saves them with the user, so they are
    # there from the moment it opens, signal or not.
    features: List[str] = []

    class Config:
        from_attributes = True
