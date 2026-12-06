"""
Company schemas
"""
from decimal import Decimal

from pydantic import BaseModel


class CompanyResponse(BaseModel):
    """The signed-in user's company: identity and the rates its screens price with."""
    id: int
    name: str
    slug: str
    hst_rate: Decimal
    labour_rate: Decimal
    redseal_rate: Decimal
    billable_km_rate: Decimal
    km_rate_own_vehicle: Decimal
    minimum_hours: Decimal
