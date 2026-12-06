"""
Application settings API endpoints
"""
from fastapi import APIRouter
from pydantic import BaseModel

from ..services.app_settings import get_setting_value, set_setting_value
from .deps import DBSession, ManagerUser

router = APIRouter()


class InvoiceStartNumberUpdate(BaseModel):
    value: int


@router.get("/invoice-start-number")
def get_invoice_start_number(
    session: DBSession,
    current_user: ManagerUser,
):
    """Get the configured invoice starting number"""
    value = get_setting_value(session, "invoice_start_number")
    return {"value": int(value) if value else 1}


@router.put("/invoice-start-number")
def set_invoice_start_number(
    data: InvoiceStartNumberUpdate,
    session: DBSession,
    current_user: ManagerUser,
):
    """Set the minimum invoice starting number"""
    set_setting_value(session, "invoice_start_number", str(data.value))
    session.commit()
    return {"value": data.value}
