"""
Shared setup for tests that build their own in-memory database.
"""
from sqlmodel import Session, select

from app.models import Company, Plan
from app.models.plan import STANDARD_PLAN, CompanyFeatureOverride, Feature
from app.services.job_cost import CompanyRates
from app.tenancy import scope_to_company

TEST_COMPANY_ID = 1


def standard_plan_id(session: Session) -> int:
    """The standard plan, created the first time a test database needs it (0102 seeds it for real)."""
    plan = session.exec(select(Plan).where(Plan.code == STANDARD_PLAN)).first()
    if plan is None:
        plan = Plan(code=STANDARD_PLAN, name="Standard")
        session.add(plan)
        session.flush()
    return plan.id


def add_company(engine, company_id: int = TEST_COMPANY_ID, slug: str = "test-co", **fields) -> int:
    with Session(engine) as session:
        fields.setdefault("name", f"Company {slug}")
        session.add(Company(id=company_id, slug=slug, plan_id=standard_plan_id(session), **fields))
        session.commit()
    return company_id


def company_session(engine, company_id: int = TEST_COMPANY_ID) -> Session:
    """A session that sees and writes one company's rows, as an authenticated request does."""
    return scope_to_company(Session(engine), company_id)


# A company created today starts with Just Jon's rates, so the characterization tests
# pin the figures for exactly that company.
JUST_JON_RATES = CompanyRates.for_company(Company(name="Just Jon", slug="justjon"))


def give_feature(engine, code: str, company_id: int = TEST_COMPANY_ID, enabled: bool = True) -> None:
    """Turn a feature on (or off) for one company through an override, as is done for Just Jon."""
    with Session(engine) as session:
        feature = session.exec(select(Feature).where(Feature.code == code)).first()
        if feature is None:
            feature = Feature(code=code, name=code)
            session.add(feature)
            session.flush()
        session.add(CompanyFeatureOverride(company_id=company_id, feature_id=feature.id, enabled=enabled))
        session.commit()
