"""
Plans and the features they include. A company gets a feature from its plan or from an
override, such as an existing customer kept on the estimator without paying for it.
"""
from sqlmodel import SQLModel, Field

from .company import CompanyOwned

STANDARD_PLAN = "standard"
ESTIMATOR_FEATURE = "estimator"


class Plan(SQLModel, table=True):
    __tablename__ = "plan"

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(unique=True, index=True, max_length=50)
    name: str = Field(max_length=100)


class Feature(SQLModel, table=True):
    __tablename__ = "feature"

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(unique=True, index=True, max_length=50)
    name: str = Field(max_length=100)


class PlanFeature(SQLModel, table=True):
    __tablename__ = "plan_feature"

    plan_id: int = Field(foreign_key="plan.id", primary_key=True)
    feature_id: int = Field(foreign_key="feature.id", primary_key=True)


class CompanyFeatureOverride(CompanyOwned, table=True):
    """Turns one feature on or off for one company, whatever its plan says."""
    __tablename__ = "company_feature_override"

    company_id: int | None = Field(default=None, foreign_key="company.id", primary_key=True)
    feature_id: int = Field(foreign_key="feature.id", primary_key=True)
    enabled: bool
    note: str | None = Field(default=None, max_length=200)
