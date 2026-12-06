"""
Database configuration with SQLModel
"""
import logging
from sqlmodel import Session, create_engine
from typing import Generator

logger = logging.getLogger(__name__)

from .config import settings
from . import tenancy  # noqa: F401  registers the company filter on every Session

# Create engine based on DATABASE_URL
connect_args = {}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args = {"check_same_thread": False}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=False,  # Set to True for SQL debugging
)


def get_session() -> Generator[Session, None, None]:
    """A session with no company yet; routes use DBSession or UnscopedSession from api/deps.py."""
    with Session(engine) as session:
        yield session
