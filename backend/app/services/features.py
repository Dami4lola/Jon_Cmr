"""
Which features a company has: what its plan includes, with any per-company override
laid over the top (an override turns a feature on or off whatever the plan says).
"""
from sqlalchemy import and_, or_
from sqlmodel import Session, select

from ..models import Company
from ..models.plan import CompanyFeatureOverride, Feature, PlanFeature
from ..tenancy import CompanyScopeError, session_company_id

_ENABLED_FEATURES = "enabled_features"


def enabled_features(session: Session) -> frozenset[str]:
    """
    Every feature code the session's company has, read in one query however many
    features there are.

    The answer is kept in session.info, which lives for one request, so a request that
    checks several features still asks the database once, and turning a feature on or
    off takes effect from the next request.
    """
    cached = session.info.get(_ENABLED_FEATURES)
    if cached is not None:
        return cached

    company_id = session_company_id(session)
    if company_id is None:
        raise CompanyScopeError("Features asked for on a session with no company")

    plan_id = select(Company.plan_id).where(Company.id == company_id).scalar_subquery()
    statement = (
        select(Feature.code)
        .outerjoin(
            CompanyFeatureOverride,
            and_(
                CompanyFeatureOverride.feature_id == Feature.id,
                CompanyFeatureOverride.company_id == company_id,
            ),
        )
        .outerjoin(
            PlanFeature,
            and_(PlanFeature.feature_id == Feature.id, PlanFeature.plan_id == plan_id),
        )
        .where(
            or_(
                CompanyFeatureOverride.enabled.is_(True),
                and_(CompanyFeatureOverride.feature_id.is_(None), PlanFeature.feature_id.is_not(None)),
            )
        )
    )
    features = frozenset(session.exec(statement).all())
    session.info[_ENABLED_FEATURES] = features
    return features


def company_has_feature(session: Session, code: str) -> bool:
    return code in enabled_features(session)
