"""
Companies, and the base class every company-owned table inherits from
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import JSON, CheckConstraint, Column
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import SQLModel, Field

COMPANY_STATUSES = ("trial", "active", "suspended", "cancelled")
# Companies whose people can sign in and whose background jobs run.
ACTIVE_COMPANY_STATUSES = ("trial", "active")


class Company(SQLModel, table=True):
    """One business using the portal. A new company's money settings default to Just Jon's."""
    __tablename__ = "company"
    __table_args__ = (
        CheckConstraint(
            "status IN ('trial', 'active', 'suspended', 'cancelled')", name="ck_company_status"
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=100)
    slug: str = Field(unique=True, index=True, max_length=63)
    legal_name: str | None = Field(default=None, max_length=200)
    office_address: str | None = Field(default=None, max_length=300)
    phone: str | None = Field(default=None, max_length=20)
    email: str | None = Field(default=None, max_length=255)
    hst_number: str | None = Field(default=None, max_length=30)
    logo_s3_key: str | None = Field(default=None, max_length=500)
    status: str = Field(default="active", max_length=20)
    # An IANA name such as America/Toronto; "today" for timesheets and invoices is taken here.
    timezone: str = Field(default="America/Toronto", max_length=64)
    plan_id: int | None = Field(default=None, foreign_key="plan.id", nullable=False, index=True)
    # Minor options only. Money settings stay in their own typed columns below.
    settings: dict = Field(
        default_factory=dict,
        sa_column=Column(JSON().with_variant(JSONB(), "postgresql"), nullable=False),
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_COMPANY_STATUSES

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
