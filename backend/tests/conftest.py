import os
import pytest

# Must be set before any app module is imported (SECRET_KEY has no default)
os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_obatek.db")
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import SQLModel  # noqa: E402
from app.database import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    # The app no longer creates tables on startup (start.sh migrates first), so tests do.
    SQLModel.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c
    if os.path.exists("test_obatek.db"):
        os.remove("test_obatek.db")
