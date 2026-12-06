"""
Company lookups that don't depend on the signed-in user.
"""
from sqlmodel import Session, select

from ..models import ACTIVE_COMPANY_STATUSES, Company
from ..tenancy import CompanyScopeError, session_company_id
from .job_cost import CompanyRates


def only_active_company(session: Session) -> Company | None:
    """
    The company public pages and self sign-up belong to while there is just one.

    Stands in until company subdomains and invites exist; with two or more companies
    there is no safe guess, so it returns None and the caller refuses the request.
    """
    companies = session.exec(select(Company).where(Company.status.in_(ACTIVE_COMPANY_STATUSES)).limit(2)).all()
    return companies[0] if len(companies) == 1 else None


def rates_for_session(session: Session) -> CompanyRates:
    """The money settings of the company this session is scoped to."""
    company_id = session_company_id(session)
    if company_id is None:
        raise CompanyScopeError("Company rates asked for on a session with no company")
    return CompanyRates.for_company(session.get(Company, company_id))

