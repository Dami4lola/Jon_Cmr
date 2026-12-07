"""
Company lookups that don't depend on the signed-in user.
"""
from sqlmodel import Session

from ..models import Company
from ..tenancy import CompanyScopeError, scope_to_company, session_company_id
from .auth_lookup import active_company_ids
from .job_cost import CompanyRates


def scope_to_only_active_company(session: Session) -> int | None:
    """
    Scopes the session to the company public pages and self sign-up belong to while
    there is just one, and returns its id.

    Stands in until company subdomains and invites exist; with two or more companies
    there is no safe guess, so it returns None and the caller refuses the request.
    """
    company_ids = active_company_ids(session)
    if len(company_ids) != 1:
        return None
    scope_to_company(session, company_ids[0])
    return company_ids[0]


def rates_for_session(session: Session) -> CompanyRates:
    """The money settings of the company this session is scoped to."""
    company_id = session_company_id(session)
    if company_id is None:
        raise CompanyScopeError("Company rates asked for on a session with no company")
    return CompanyRates.for_company(session.get(Company, company_id))



def office_address_for_session(session: Session) -> str | None:
    """Where the session's company measures travel distances from, if it has set one."""
    company_id = session_company_id(session)
    if company_id is None:
        raise CompanyScopeError("Office address requested from a session with no company")
    return session.get(Company, company_id).office_address
