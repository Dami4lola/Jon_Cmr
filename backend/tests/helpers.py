"""
Shared setup for tests that build their own in-memory database.
"""
from sqlmodel import Session

from app.models import Company
from app.services.job_cost import CompanyRates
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


# A company created today starts with Just Jon's rates, so the characterization tests
# pin the figures for exactly that company.
JUST_JON_RATES = CompanyRates.for_company(Company(name="Just Jon", slug="justjon"))
