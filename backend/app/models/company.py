"""
Companies, and the base class every company-owned table inherits from
"""
from datetime import datetime
from decimal import Decimal

from sqlmodel import SQLModel, Field


class Company(SQLModel, table=True):
    """One business using the portal. A new company's money settings default to Just Jon's."""
    __tablename__ = "company"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=100)
    slug: str = Field(unique=True, index=True, max_length=63)
    legal_name: str | None = Field(default=None, max_length=200)
    office_address: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    hst_number: str | None = Field(default=None, max_length=30)
    logo_s3_key: str | None = Field(default=None, max_length=500)
    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    hst_rate: Decimal = Field(default=Decimal("0.13"), max_digits=5, decimal_places=4)
    labour_rate: Decimal = Field(default=Decimal("80.00"), max_digits=6, decimal_places=2)
    redseal_rate: Decimal = Field(default=Decimal("100.00"), max_digits=6, decimal_places=2)
    billable_km_rate: Decimal = Field(default=Decimal("1.50"), max_digits=5, decimal_places=2)
    km_rate_own_vehicle: Decimal = Field(default=Decimal("0.85"), max_digits=5, decimal_places=2)
    minimum_hours: Decimal = Field(default=Decimal("4"), max_digits=4, decimal_places=2)
    company_card_digits: str = Field(default="", max_length=100)


class CompanyOwned(SQLModel):
    """
    Rows that belong to one company. app/tenancy.py filters every query on these tables
    by the session's company and stamps company_id on new rows.
    """
    company_id: int | None = Field(default=None, foreign_key="company.id", index=True, nullable=False)
