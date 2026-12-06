"""
Shared setup for tests that build their own in-memory database.
"""
from sqlmodel import Session

from app.models import Company
from app.tenancy import scope_to_company

TEST_COMPANY_ID = 1


def add_company(engine, company_id: int = TEST_COMPANY_ID, slug: str = "test-co") -> int:
    with Session(engine) as session:
        session.add(Company(id=company_id, name=f"Company {slug}", slug=slug))
        session.commit()
    return company_id


def company_session(engine, company_id: int = TEST_COMPANY_ID) -> Session:
    """A session that sees and writes one company's rows, as an authenticated request does."""
    return scope_to_company(Session(engine), company_id)
