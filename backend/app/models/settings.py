"""
Application settings model (key-value store), one set per company
"""
from sqlmodel import Field
from .company import CompanyOwned


class AppSettings(CompanyOwned, table=True):
    """Simple key-value settings table"""
    __tablename__ = "app_settings"

    company_id: int | None = Field(default=None, foreign_key="company.id", primary_key=True)
    key: str = Field(primary_key=True, max_length=100)
    value: str = Field(max_length=500)
