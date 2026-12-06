"""
Tests for the persisted Estimate builder: the pure calculation function
(_calculate_estimate_amounts) and the full CRUD + PDF API.
"""
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlalchemy.pool import StaticPool

from app.api.estimates import _calculate_estimate_amounts
from app.schemas.estimate import EstimateTaskCreate, EstimateEquipmentRowCreate, EstimateMaterialRowCreate
from tests.helpers import TEST_COMPANY_ID, add_company, company_session  # noqa: E402


def _task(phase, hours, heavy=False, redseal=False):
    return EstimateTaskCreate(
        phase=phase, description="task", hours=Decimal(str(hours)),
        uses_heavy_equipment=heavy, uses_redseal=redseal,
    )


def _equipment(category, rate, qty=1, markup=0):
    return EstimateEquipmentRowCreate(
        category=category, description="equip", rate=Decimal(str(rate)),
        quantity=Decimal(str(qty)), markup_pct=Decimal(str(markup)),
    )


def _material(qty, unit_cost):
    return EstimateMaterialRowCreate(description="material", quantity=Decimal(str(qty)), unit_cost=Decimal(str(unit_cost)))


class TestCalculateEstimateAmounts:
    def test_matches_sample_estimate(self):
        """Verified against the user-provided sample: 66.5 total hours, 2 techs,
        $80/hr standard rate -> $10,640 labour, ceil(66.5/7) = 10 travel days."""
        tasks = [
            *[_task("preplanning", h) for h in [3, 1, 2, 1.5, 2, 4, 3, 1]],
            _task("preplanning", 1, heavy=True),
            _task("preplanning", 4, heavy=True),
            *[_task("build", h) for h in [12, 10, 5, 3, 6, 0.5, 1]],
            _task("build", 1, heavy=True),
            *[_task("finishing", h) for h in [1.5, 2, 1]],
            _task("finishing", 1, heavy=True),
        ]
        amounts = _calculate_estimate_amounts(
            tasks=tasks, equipment_rows=[], material_rows=[],
            crew_size=2, techs_traveling=2, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=True,
        )
        assert amounts["total_hours"] == Decimal("66.5")
        assert amounts["travel_days"] == 10
        assert amounts["labour_amount"] == Decimal("10640.00")

    def test_travel_amount_scales_with_days(self):
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 14)], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=2, distance_km=Decimal("20"), km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=True,
        )
        # 14 hours -> ceil(14/7) = 2 days; 2 techs * 20km * $1.50 * 2 days = $120
        assert amounts["travel_days"] == 2
        assert amounts["travel_amount"] == Decimal("120.00")

    def test_no_distance_means_no_travel_charge(self):
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 10)], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=True,
        )
        assert amounts["travel_amount"] == Decimal("0.00")

    def test_zero_hours_means_zero_travel_days(self):
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=Decimal("20"), km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=True,
        )
        assert amounts["travel_days"] == 0
        assert amounts["travel_amount"] == Decimal("0.00")

    def test_equipment_category_rollup(self):
        equipment_rows = [
            _equipment("heavy", 100),
            _equipment("ownedRental", 50),
            _equipment("scaffolding", 30),
            _equipment("rentalVillage", 20),
            _equipment("fuel", 40),
        ]
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=equipment_rows, material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=True,
        )
        assert amounts["heavy_equipment_amount"] == Decimal("100.00")
        assert amounts["fuel_amount"] == Decimal("40.00")
        # ownedRental + scaffolding + rentalVillage = 50 + 30 + 20
        assert amounts["rental_amount"] == Decimal("100.00")

    def test_materials_amount_sums_quantity_times_unit_cost(self):
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=[], material_rows=[_material(3, 10), _material(2, 5)],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=True,
        )
        assert amounts["materials_amount"] == Decimal("40.00")

    def test_admin_fee_excluded_when_toggle_off(self):
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("100"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=False, include_hst=True,
        )
        assert amounts["subtotal"] == Decimal("0.00")

    def test_hst_excluded_when_toggle_off(self):
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("100"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["hst_amount"] == Decimal("0.00")
        assert amounts["total"] == amounts["subtotal"] == Decimal("100.00")

    def test_dump_and_permits_are_flat_additions(self):
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("50"), permits_fee=Decimal("75"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["subtotal"] == Decimal("125.00")

    def test_redseal_hours_bill_at_the_redseal_rate_instead_of_standard(self):
        # Changed 2026-09-17 by request: Red Seal hours used to bill at BOTH rates
        # ($80 + $100 = $180/hr). They now bill $100/hr instead of $80 - the Red Seal
        # tech-hours are netted out of standard labour.
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 10, redseal=True)], equipment_rows=[], material_rows=[],
            crew_size=2, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=1, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        # 20 tech-hours total (10 hrs x crew of 2). The Red Seal tech's 10 move to
        # $100/hr; the other tech's 10 stay at $80/hr. Was 1600 + 1000 = 2600.
        assert amounts["labour_amount"] == Decimal("800.00")
        assert amounts["redseal_amount"] == Decimal("1000.00")
        assert amounts["subtotal"] == Decimal("1800.00")

    def test_redseal_premium_only_counts_tagged_task_hours(self):
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 10, redseal=True), _task("build", 5, redseal=False)],
            equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=1, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["total_hours"] == Decimal("15.00")
        assert amounts["redseal_amount"] == Decimal("1000.00")  # only the 10 tagged hours
        # The 10 tagged hours left standard labour; only the 5 untagged remain.
        assert amounts["labour_amount"] == Decimal("400.00")

    def test_redseal_amount_is_zero_with_no_redseal_techs(self):
        # Tasks tagged Red Seal but no Red Seal techs assigned -> no premium
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 10, redseal=True)], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["redseal_amount"] == Decimal("0.00")

    @pytest.mark.parametrize(
        "hours,expected_travel_days,expected_periods",
        [
            (35, 5, 1),     # 5 travel days -> exactly 1 admin fee (5-day work week)
            (42, 6, 2),     # 6 travel days -> rounds up into a 2nd fee
            (70, 10, 2),    # 10 travel days -> exactly 2 admin fees
            (77, 11, 3),    # 11 travel days -> rounds up into a 3rd fee
            (105, 15, 3),   # 15 travel days -> exactly 3 admin fees
            (66.5, 10, 2),  # sample estimate: 10 travel days -> 2 admin fees
        ],
    )
    def test_admin_fee_rounds_up_any_partial_5day_workweek(self, hours, expected_travel_days, expected_periods):
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", hours)], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("50"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["travel_days"] == expected_travel_days
        assert amounts["admin_amount"] == Decimal("50.00") * expected_periods

    def test_admin_fee_applies_once_for_a_short_job_under_5_days(self):
        # 10 hours -> 2 travel days (under a full 5-day work week), but the
        # admin fee still applies once since there's real work on the job.
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 10)], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("50"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["travel_days"] == 2
        assert amounts["admin_amount"] == Decimal("50.00")

    def test_admin_fee_is_zero_with_no_tasks(self):
        # No tasks at all -> nothing to charge an admin fee against yet
        amounts = _calculate_estimate_amounts(
            tasks=[], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("50"),
            redseal_techs=0, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        assert amounts["travel_days"] == 0
        assert amounts["admin_amount"] == Decimal("0.00")


@pytest.fixture
def client():
    import os
    os.environ.setdefault("SECRET_KEY", "test-secret-key-not-for-production")

    from app.main import app
    from app.api import deps

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    add_company(engine)

    def override_get_session():
        with Session(engine) as s:
            yield s

    # Mirrors the role predicates on models.User; keep in sync when new ones are
    # added, or every estimator-gated route 500s here instead of returning 403.
    class FakeManager:
        id = 1
        is_active = True
        company_id = TEST_COMPANY_ID
        is_manager = True
        is_admin = True
        can_use_estimator = True

    def override_get_current_user():
        return FakeManager()

    app.dependency_overrides[deps.get_session] = override_get_session
    app.dependency_overrides[deps.get_current_user] = override_get_current_user

    yield TestClient(app)

    app.dependency_overrides.clear()


MINIMAL_PAYLOAD = {
    "scope_of_work": "Test job",
    "crew_size": 2,
    "techs_traveling": 2,
    "dump_fee": 0,
    "permits_fee": 0,
    "admin_fee": 50,
    "redseal_techs": 0,
    "redseal_rate": 100,
    "include_admin_fee": True,
    "include_hst": True,
    "tasks": [
        {"phase": "preplanning", "description": "Prep", "hours": 3.5, "uses_heavy_equipment": False, "uses_redseal": False, "sort_order": 0},
        {"phase": "build", "description": "Build", "hours": 10, "uses_heavy_equipment": True, "uses_redseal": False, "sort_order": 0},
    ],
    "equipment_rows": [
        {"category": "heavy", "description": "Excavator", "rate": 100, "unit": "per day", "quantity": 1, "markup_pct": 0, "sort_order": 0},
    ],
    "material_rows": [
        {"description": "Lumber", "quantity": 2, "unit_cost": 25, "sort_order": 0},
    ],
}


class TestEstimateApi:
    def test_create_and_get(self, client):
        resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        assert resp.status_code == 201
        data = resp.json()
        assert data["total_hours"] == "13.50"
        assert data["estimate_number"].startswith("EST-")
        assert len(data["tasks"]) == 2
        assert len(data["equipment_rows"]) == 1
        assert len(data["material_rows"]) == 1

        get_resp = client.get(f"/api/estimates/{data['id']}")
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == data["id"]

    def test_update_replaces_child_rows_and_recomputes(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]

        updated_payload = dict(MINIMAL_PAYLOAD)
        updated_payload["tasks"] = [
            {"phase": "finishing", "description": "Only task now", "hours": 5, "uses_heavy_equipment": False, "sort_order": 0},
        ]
        update_resp = client.put(f"/api/estimates/{estimate_id}", json=updated_payload)
        assert update_resp.status_code == 200
        data = update_resp.json()
        assert len(data["tasks"]) == 1
        assert data["tasks"][0]["description"] == "Only task now"
        assert data["total_hours"] == "5.00"

    def test_list_filters_standalone(self, client):
        client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        resp = client.get("/api/estimates/", params={"standalone": True})
        assert resp.status_code == 200
        assert len(resp.json()) == 1

    def test_pdf_download(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]
        pdf_resp = client.get(f"/api/estimates/{estimate_id}/pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content[:4] == b"%PDF"

    def test_customer_pdf_download(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]
        pdf_resp = client.get(f"/api/estimates/{estimate_id}/pdf", params={"customer": True})
        assert pdf_resp.status_code == 200
        assert pdf_resp.content[:4] == b"%PDF"
        assert "_Customer.pdf" in pdf_resp.headers["content-disposition"]

    def test_detailed_pdf_download(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]
        pdf_resp = client.get(f"/api/estimates/{estimate_id}/pdf", params={"version": "detailed"})
        assert pdf_resp.status_code == 200
        assert pdf_resp.content[:4] == b"%PDF"
        assert "_Detailed.pdf" in pdf_resp.headers["content-disposition"]

    def test_version_takes_precedence_over_legacy_customer_flag(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]
        pdf_resp = client.get(
            f"/api/estimates/{estimate_id}/pdf", params={"version": "full", "customer": True}
        )
        assert pdf_resp.status_code == 200
        assert 'filename="Estimate_' in pdf_resp.headers["content-disposition"]
        assert "_Customer" not in pdf_resp.headers["content-disposition"]

    def test_unknown_pdf_version_is_rejected(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]
        pdf_resp = client.get(f"/api/estimates/{estimate_id}/pdf", params={"version": "summary"})
        assert pdf_resp.status_code == 422

    def test_delete(self, client):
        create_resp = client.post("/api/estimates/", json=MINIMAL_PAYLOAD)
        estimate_id = create_resp.json()["id"]
        del_resp = client.delete(f"/api/estimates/{estimate_id}")
        assert del_resp.status_code == 204
        get_resp = client.get(f"/api/estimates/{estimate_id}")
        assert get_resp.status_code == 404

    def test_preview_does_not_persist(self, client):
        resp = client.post("/api/estimates/preview", json=MINIMAL_PAYLOAD)
        assert resp.status_code == 200
        assert resp.json()["total_hours"] == "13.50"
        list_resp = client.get("/api/estimates/", params={"standalone": True})
        assert len(list_resp.json()) == 0

    def test_duplicate_job_id_rejected(self, client):
        job_resp = client.post(
            "/api/jobs/",
            json={"client_id": self._make_client(client), "title": "Test job", "details": "x"},
        )
        job_id = job_resp.json()["id"]

        payload = dict(MINIMAL_PAYLOAD)
        payload["job_id"] = job_id
        first = client.post("/api/estimates/", json=payload)
        assert first.status_code == 201

        second = client.post("/api/estimates/", json=payload)
        assert second.status_code == 400

    def test_duplicate_is_a_fresh_draft_with_the_same_contents(self, client):
        payload = {**MINIMAL_PAYLOAD, "notes": "Gate code 1234"}
        original = client.post("/api/estimates/", json=payload).json()

        resp = client.post(f"/api/estimates/{original['id']}/duplicate")
        assert resp.status_code == 201
        copy = resp.json()

        assert copy["id"] != original["id"]
        assert copy["estimate_number"] != original["estimate_number"]
        assert copy["status"] == "draft"
        for field in ("scope_of_work", "notes", "crew_size", "techs_traveling", "admin_fee",
                      "total_hours", "subtotal", "hst_amount", "total"):
            assert copy[field] == original[field], field
        for rows in ("tasks", "equipment_rows", "material_rows", "scaffolding_rows", "tooling_rows"):
            assert self._without_ids(copy[rows]) == self._without_ids(original[rows]), rows
            assert all(r["id"] not in {o["id"] for o in original[rows]} for r in copy[rows]), rows

        # The original is untouched
        assert client.get(f"/api/estimates/{original['id']}").json()["tasks"] == original["tasks"]

    def test_duplicate_of_a_sent_estimate_is_a_draft(self, client):
        original = client.post("/api/estimates/", json=MINIMAL_PAYLOAD).json()
        sent = client.put(f"/api/estimates/{original['id']}", json={**MINIMAL_PAYLOAD, "status": "sent"})
        assert sent.json()["status"] == "sent"

        copy = client.post(f"/api/estimates/{original['id']}/duplicate").json()
        assert copy["status"] == "draft"

    def test_duplicate_of_a_job_linked_estimate_is_standalone(self, client):
        job_resp = client.post(
            "/api/jobs/",
            json={"client_id": self._make_client(client), "title": "Test job", "details": "x"},
        )
        linked = client.post("/api/estimates/", json={**MINIMAL_PAYLOAD, "job_id": job_resp.json()["id"]}).json()
        assert linked["job"] is not None

        copy = client.post(f"/api/estimates/{linked['id']}/duplicate").json()
        assert copy["job"] is None
        assert copy["client"] == linked["client"]

        standalone_ids = {e["id"] for e in client.get("/api/estimates/", params={"standalone": True}).json()}
        assert copy["id"] in standalone_ids
        assert linked["id"] not in standalone_ids

    def test_duplicate_missing_estimate_is_404(self, client):
        assert client.post("/api/estimates/999999/duplicate").status_code == 404

    @staticmethod
    def _without_ids(rows):
        return [{k: v for k, v in r.items() if k != "id"} for r in rows]

    @staticmethod
    def _make_client(client):
        resp = client.post(
            "/api/clients/",
            json={"name": "Test Client", "address": "1 Test St", "phone_number": "613-555-0142"},
        )
        return resp.json()["id"]


class TestRedSealTechClamping:
    """Red Seal techs are a subset of the crew, so they cannot exceed it."""

    def test_redseal_techs_are_clamped_to_crew_size(self):
        over = _calculate_estimate_amounts(
            tasks=[_task("build", 10, redseal=True)], equipment_rows=[], material_rows=[],
            crew_size=2, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=5, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )
        exact = _calculate_estimate_amounts(
            tasks=[_task("build", 10, redseal=True)], equipment_rows=[], material_rows=[],
            crew_size=2, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=2, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )

        assert over["subtotal"] == exact["subtotal"]
        assert over["labour_amount"] == Decimal("0.00")
        assert over["redseal_amount"] == Decimal("2000.00")

    def test_labour_never_goes_negative(self):
        amounts = _calculate_estimate_amounts(
            tasks=[_task("build", 10, redseal=True)], equipment_rows=[], material_rows=[],
            crew_size=1, techs_traveling=1, distance_km=None, km_rate=Decimal("1.50"),
            dump_fee=Decimal("0"), permits_fee=Decimal("0"), admin_fee=Decimal("0"),
            redseal_techs=1, redseal_rate=Decimal("100"), include_admin_fee=True, include_hst=False,
        )

        assert amounts["labour_amount"] == Decimal("0.00")
        assert amounts["redseal_amount"] == Decimal("1000.00")
