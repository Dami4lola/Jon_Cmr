"""
Authentication API endpoints

Before sign-in nothing says which company a request belongs to, so these routes find
the account through services/auth_lookup.py, then scope the session to its company.
"""
import logging
from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends, Body, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel
from sqlmodel import select

from ..config import settings
from ..models import ACTIVE_COMPANY_STATUSES, Company, PasswordResetToken, User, Worker
from ..schemas.auth import Token, RegisterRequest, UserResponse, ForgotPasswordRequest, ResetPasswordRequest, ChangePasswordRequest, MessageResponse
from ..services.features import enabled_features
from ..services.auth import decode_token, get_password_hash, token_hash, verify_and_upgrade_password, verify_password
from ..services.auth_lookup import find_account_by_email, find_login, find_reset_token
from ..services.companies import scope_to_only_active_company
from ..services.email import send_password_reset_email
from ..services.sessions import SessionRefused, end_all_sessions, issue_password_reset, refresh_session, start_session
from ..seed import get_role_by_name
from ..rate_limit import limiter
from ..tenancy import scope_to_company
from .deps import DBSession, CurrentUser, UnscopedSession

logger = logging.getLogger(__name__)

router = APIRouter()

WRONG_LOGIN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Incorrect username or password",
    headers={"WWW-Authenticate": "Bearer"},
)
BAD_RESET_TOKEN = HTTPException(
    status_code=status.HTTP_400_BAD_REQUEST,
    detail="Invalid or expired reset token",
)


@router.post("/login", response_model=Token)
@limiter.limit("10/minute;50/hour")
def login(
    request: Request,
    session: UnscopedSession,
    form_data: OAuth2PasswordRequestForm = Depends(),
):
    """
    OAuth2 compatible login endpoint.
    Returns JWT access and refresh tokens.
    """
    candidate = find_login(session, form_data.username)
    if candidate is None:
        logger.warning("LOGIN_FAIL: unknown username")
        raise WRONG_LOGIN

    password_ok, upgraded_hash = verify_and_upgrade_password(form_data.password, candidate.hashed_password)
    if not password_ok:
        logger.warning(f"LOGIN_FAIL: password mismatch for user id {candidate.user_id}")
        raise WRONG_LOGIN

    if not candidate.user_is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is disabled",
        )
    if candidate.company_status not in ACTIVE_COMPANY_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This company's account is suspended",
        )

    scope_to_company(session, candidate.company_id)
    user = session.get(User, candidate.user_id)
    if upgraded_hash:
        user.hashed_password = upgraded_hash
        session.add(user)

    tokens = start_session(session, user)
    return Token(access_token=tokens.access_token, refresh_token=tokens.refresh_token, token_type="bearer")


class RegisterResponse(BaseModel):
    """Registration response with token and user"""
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


@router.post("/register", response_model=RegisterResponse)
@limiter.limit("5/hour")
def register(
    request: Request,
    session: UnscopedSession,
    data: RegisterRequest,
):
    """
    Register a new user account.
    Creates user and worker profile with default 'worker' role.
    Returns access token for immediate login.
    """
    # Usernames and emails are unique across every company.
    if find_login(session, data.username):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already registered",
        )
    if find_account_by_email(session, data.email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email already registered",
        )

    if scope_to_only_active_company(session) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sign-up is closed. Ask your manager for an invite.",
        )

    worker_role = get_role_by_name(session, "worker")
    if not worker_role:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Worker role not found. Database may not be seeded.",
        )

    user = User(
        username=data.username,
        email=data.email,
        hashed_password=get_password_hash(data.password),
        is_active=True,
    )
    user.roles.append(worker_role)
    session.add(user)
    session.flush()
    worker = Worker(user_id=user.id, name=data.name)
    session.add(worker)
    session.commit()
    session.refresh(user)
    session.refresh(worker)

    tokens = start_session(session, user)
    return RegisterResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        token_type="bearer",
        user=UserResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            is_active=user.is_active,
            roles=[r.name for r in user.roles],
            created_at=user.created_at,
            worker_id=worker.id,
            worker_name=worker.name,
        ),
    )


@router.get("/me", response_model=UserResponse)
def get_current_user_info(
    session: DBSession,
    current_user: CurrentUser,
):
    """Get current authenticated user info"""
    # Get worker profile if exists
    statement = select(Worker).where(Worker.user_id == current_user.id)
    worker = session.exec(statement).first()

    return UserResponse(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        is_active=current_user.is_active,
        roles=[r.name for r in current_user.roles],
        created_at=current_user.created_at,
        worker_id=worker.id if worker else None,
        worker_name=worker.name if worker else None,
        idle_timeout_minutes=settings.IDLE_TIMEOUT_MINUTES,
        idle_warning_minutes=settings.IDLE_WARNING_MINUTES,
        features=sorted(enabled_features(session)),
    )


@router.post("/refresh", response_model=Token)
def refresh_token(
    session: UnscopedSession,
    refresh_token: str = Body(..., embed=True),
    last_activity_at: datetime | None = Body(None, embed=True),
):
    """
    Swaps a refresh token for a new pair, unless the session has ended: revoked, past its
    seven days, idle past the limit (last_activity_at is when the person last tapped or
    typed), or the person or company can no longer sign in.
    """
    payload = decode_token(refresh_token)
    company_id = payload.get("company_id") if payload else None
    if not payload or payload.get("type") != "refresh" or not isinstance(company_id, int):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    scope_to_company(session, company_id)
    try:
        tokens = refresh_session(session, refresh_token, last_activity_at)
    except SessionRefused as refused:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(refused))
    return Token(access_token=tokens.access_token, refresh_token=tokens.refresh_token, token_type="bearer")


@router.post("/forgot-password", response_model=MessageResponse)
@limiter.limit("5/hour")
def forgot_password(
    request: Request,
    session: UnscopedSession,
    data: ForgotPasswordRequest,
):
    """
    Request a password reset email.
    Always returns success to prevent email enumeration.
    """
    account = find_account_by_email(session, data.email)

    if account and account.user_is_active:
        scope_to_company(session, account.company_id)
        token = issue_password_reset(session, account.user_id)
        company_name = session.get(Company, account.company_id).name
        try:
            send_password_reset_email(data.email, token, company_name)
        except Exception:
            # Log but don't expose email sending failures to the user
            logger.exception("Password reset email failed to send")

    return MessageResponse(message="If an account exists with that email, you will receive a password reset link.")


@router.post("/reset-password", response_model=MessageResponse)
@limiter.limit("10/hour")
def reset_password(
    request: Request,
    session: UnscopedSession,
    data: ResetPasswordRequest,
):
    """Reset password using a reset link, which works once. Signs the person out everywhere."""
    record = find_reset_token(session, token_hash(data.token))
    if record is None or record.used_at is not None or record.expires_at <= datetime.utcnow():
        raise BAD_RESET_TOKEN

    scope_to_company(session, record.company_id)
    user = session.get(User, record.user_id)
    if not user or not user.is_active:
        raise BAD_RESET_TOKEN

    reset_token = session.get(PasswordResetToken, record.token_id)
    reset_token.used_at = datetime.utcnow()
    user.hashed_password = get_password_hash(data.new_password)
    end_all_sessions(session, user.id)
    session.add_all([reset_token, user])
    session.commit()

    return MessageResponse(message="Your password has been reset successfully.")


@router.post("/change-password", response_model=MessageResponse)
def change_password(
    session: DBSession,
    current_user: CurrentUser,
    data: ChangePasswordRequest,
):
    """Change password for the currently authenticated user"""
    if not verify_password(data.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect",
        )

    current_user.hashed_password = get_password_hash(data.new_password)
    session.add(current_user)
    session.commit()

    return MessageResponse(message="Password changed successfully.")
