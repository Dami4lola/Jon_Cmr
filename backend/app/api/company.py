"""
The signed-in user's own company
"""
from fastapi import APIRouter

from ..models import Company
from ..schemas.company import CompanyResponse
from .deps import CurrentUser, DBSession

router = APIRouter()


@router.get("", response_model=CompanyResponse)
def get_my_company(session: DBSession, current_user: CurrentUser):
    """The company the signed-in user belongs to, with the rates its screens price with"""
    company = session.get(Company, current_user.company_id)
    return CompanyResponse.model_validate(company, from_attributes=True)
