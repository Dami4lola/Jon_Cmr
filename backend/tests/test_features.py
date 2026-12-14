"""
A company's features: what its plan includes, with per-company overrides on top, read in
one query per request however many features there are.
"""
import pytest
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine, select
from sqlalchemy.pool import StaticPool

from app.models import Company, Plan
from app.models.plan import CompanyFeatureOverride, Feature, PlanFeature
from app.services.features import company_has_feature, enabled_features
from app.tenancy import CompanyScopeError
from tests.helpers import TEST_COMPANY_ID, add_company, company_session, give_feature

OTHER_COMPANY_ID = 2


@pytest.fixture
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    add_company(engine)
    add_company(engine, company_id=OTHER_COMPANY_ID, slug="other-co")
    return engine


def add_features_to_plan(engine, codes: list[str]) -> None:
    with Session(engine) as session:
        plan_id = session.exec(select(Company.plan_id).where(Company.id == TEST_COMPANY_ID)).one()
        for code in codes:
            feature = session.exec(select(Feature).where(Feature.code == code)).first()
            if feature is None:
                feature = Feature(code=code, name=code)
                session.add(feature)
                session.flush()
            session.add(PlanFeature(plan_id=plan_id, feature_id=feature.id))
        session.commit()


def features_of(engine, company_id: int = TEST_COMPANY_ID) -> frozenset[str]:
    with company_session(engine, company_id) as session:
        return enabled_features(session)


class TestWhichFeatures:
    def test_a_company_has_its_plans_features(self, engine):
        add_features_to_plan(engine, ["estimator"])

        assert features_of(engine) == {"estimator"}

    def test_an_override_turns_on_a_feature_the_plan_lacks(self, engine):
        give_feature(engine, "invoice_templates")

        assert features_of(engine) == {"invoice_templates"}

    def test_an_override_turns_off_a_feature_the_plan_has(self, engine):
        add_features_to_plan(engine, ["estimator"])
        give_feature(engine, "estimator", enabled=False)

        assert features_of(engine) == frozenset()

    def test_another_companys_override_is_not_this_companys(self, engine):
        give_feature(engine, "invoice_templates", company_id=OTHER_COMPANY_ID)

        assert features_of(engine) == frozenset()
        assert features_of(engine, OTHER_COMPANY_ID) == {"invoice_templates"}

    def test_a_feature_in_another_plan_is_not_this_companys(self, engine):
        with Session(engine) as session:
            other_plan = Plan(code="premium", name="Premium")
            feature = Feature(code="payroll_export", name="Payroll export")
            session.add(other_plan)
            session.add(feature)
            session.flush()
            session.add(PlanFeature(plan_id=other_plan.id, feature_id=feature.id))
            session.commit()

        assert features_of(engine) == frozenset()

    def test_a_session_with_no_company_is_refused(self, engine):
        with Session(engine) as session, pytest.raises(CompanyScopeError):
            enabled_features(session)

    def test_company_has_feature(self, engine):
        give_feature(engine, "invoice_templates")

        with company_session(engine) as session:
            assert company_has_feature(session, "invoice_templates")
            assert not company_has_feature(session, "estimator")


class TestStaysFast:
    def test_fifty_features_take_one_query_per_request(self, engine):
        plan_codes = [f"plan_feature_{i}" for i in range(25)]
        add_features_to_plan(engine, plan_codes)
        for i in range(25):
            give_feature(engine, f"override_feature_{i}")
        for code in plan_codes[:5]:
            give_feature(engine, code, enabled=False)

        statements = []

        def count(conn, cursor, statement, *args):
            if "feature" in statement:
                statements.append(statement)

        event.listen(engine, "before_cursor_execute", count)
        try:
            with company_session(engine) as session:
                every_code = plan_codes + [f"override_feature_{i}" for i in range(25)]
                answers = {code: company_has_feature(session, code) for code in every_code}
        finally:
            event.remove(engine, "before_cursor_execute", count)

        assert len(statements) == 1
        assert sum(answers.values()) == 45
        assert not any(answers[code] for code in plan_codes[:5])

    def test_a_new_request_sees_a_change(self, engine):
        assert features_of(engine) == frozenset()

        give_feature(engine, "invoice_templates")

        assert features_of(engine) == {"invoice_templates"}


class TestSignedInUser:
    def test_auth_me_lists_the_companys_features(self, engine):
        from fastapi.testclient import TestClient
        from sqlalchemy.orm import selectinload
        from app.main import app
        from app.api import deps
        from app.models import User

        give_feature(engine, "invoice_templates")
        with company_session(engine) as session:
            user = User(username="jon", email="jon@example.com", hashed_password="x")
            session.add(user)
            session.commit()
            user = session.exec(select(User).options(selectinload(User.roles))).one()
            session.expunge(user)

        def scoped_session():
            with company_session(engine) as s:
                yield s

        app.dependency_overrides[deps.get_session] = scoped_session
        app.dependency_overrides[deps.get_current_user] = lambda: user
        try:
            response = TestClient(app).get("/api/auth/me")
        finally:
            app.dependency_overrides.clear()

        assert response.status_code == 200
        assert response.json()["features"] == ["invoice_templates"]
