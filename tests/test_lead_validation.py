"""Unit and API tests for lead capture, validation, standardization, deduplication, and enrichment."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.database import DatabaseManager
from app.main import create_app
from app.models import LeadCreateRequest
from app.services.enrichment_service import EnrichmentService
from app.services.lead_service import (
    LeadService,
    LeadValidationError,
    standardize_company_name,
    standardize_country,
    standardize_industry,
    standardize_job_title,
)


@pytest.fixture()
def temp_db(tmp_path: Path) -> DatabaseManager:
    db = DatabaseManager(tmp_path / "test_growthpilot.db")
    db.init_db()
    return db


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "api_test.db")
    return TestClient(app)


def test_standardization_helpers() -> None:
    assert standardize_company_name("  northstar systems inc.  ") == "Northstar Systems Inc."
    assert standardize_industry("saas") == "SaaS"
    assert standardize_industry("BPO") == "Business Process Outsourcing"
    assert standardize_industry("Software as a Service") == "SaaS"
    assert standardize_job_title("chief operating officer") == "COO"
    assert standardize_job_title("RevOps Manager") == "Revenue Operations Manager"
    assert standardize_country("USA") == "United States"
    assert standardize_country("u.k.") == "United Kingdom"


def test_create_lead_validation_and_rejected_logging(temp_db: DatabaseManager) -> None:
    service = LeadService(temp_db)

    # Missing mandatory fields
    with pytest.raises(LeadValidationError) as exc_info:
        service.create_lead(LeadCreateRequest(first_name="", email="", company_name=""))
    assert set(exc_info.value.missing_fields) == {"first_name", "email", "company_name"}
    assert exc_info.value.rejection_id is not None

    # Invalid email format
    with pytest.raises(LeadValidationError) as exc_bad_email:
        service.create_lead(
            LeadCreateRequest(
                first_name="Elena",
                email="not-an-email",
                company_name="Meridian Labs",
            )
        )
    assert not exc_bad_email.value.is_duplicate

    rejected = service.list_rejected_leads()
    assert len(rejected) == 2


def test_duplicate_prevention_case_insensitive(temp_db: DatabaseManager) -> None:
    service = LeadService(temp_db)
    created = service.create_lead(
        LeadCreateRequest(
            first_name="Aarav",
            last_name="Patel",
            email="Aarav.Patel@NorthstarLabs.example.com",
            job_title="RevOps Manager",
            company_name="  northstar labs inc. ",
            industry="b2b saas",
            employee_count=180,
            country="USA",
            lead_source="Website Demo Request",
        )
    )
    assert created.email == "aarav.patel@northstarlabs.example.com"
    assert created.company_name == "Northstar Labs Inc."
    assert created.industry == "SaaS"
    assert created.job_title == "Revenue Operations Manager"
    assert created.country == "United States"

    # Attempt duplicate with different casing/whitespace
    with pytest.raises(LeadValidationError) as exc_dup:
        service.create_lead(
            LeadCreateRequest(
                first_name="Aarav",
                email="  AARAV.PATEL@NORTHSTARLABS.EXAMPLE.COM  ",
                company_name="Northstar Labs",
            )
        )
    assert exc_dup.value.is_duplicate is True
    rejected_dups = service.list_rejected_leads(duplicates_only=True)
    assert len(rejected_dups) == 1
    assert rejected_dups[0].is_duplicate is True


def test_enrichment_separates_verified_and_inferred(temp_db: DatabaseManager) -> None:
    lead_service = LeadService(temp_db)
    enrichment_service = EnrichmentService(temp_db)

    lead = lead_service.create_lead(
        LeadCreateRequest(
            first_name="Maya",
            last_name="Nair",
            email="maya.nair@clearpathops.example.com",
            job_title="COO",
            company_name="Clearpath Ops",
            industry="SaaS",
            employee_count="invalid_num",  # Gracefully ignored & flagged
            country="United Kingdom",
            lead_source="Website Demo Request",
        )
    )
    assert lead.employee_count is None

    enriched = enrichment_service.enrich_lead(lead.lead_id)
    assert enriched["industry_category"] == "Core ICP"
    assert enriched["company_size_band"] == "Unknown"
    assert enriched["decision_maker_category"] == "Executive Decision Maker"
    assert enriched["company_domain"] == "clearpathops.example.com"
    assert "employee_count" in enriched["missing_fields"]
    assert "use_case_notes" in enriched["missing_fields"]

    by_field = {rec["field_name"]: rec for rec in enriched["enrichments"]}
    assert by_field["industry"]["verification_status"] == "verified"
    assert by_field["industry"]["enrichment_source"] == "lead_submission"
    assert by_field["industry_category"]["verification_status"] == "inferred"
    assert by_field["industry_category"]["enrichment_source"] == "icp_taxonomy_rules"
    assert by_field["company_domain"]["verification_status"] == "inferred"
    assert by_field["company_domain"]["enrichment_source"] == "email_domain_heuristic"


def test_end_to_end_api_and_synthetic_csv_import(client: TestClient) -> None:
    csv_path = Path(__file__).resolve().parent.parent / "data" / "synthetic_leads.csv"
    assert csv_path.exists(), "Synthetic leads CSV must exist before running Phase 2 tests."

    # 1. Import 550 synthetic leads via API
    csv_text = csv_path.read_text(encoding="utf-8")
    resp = client.post(
        "/api/v1/leads/import?auto_enrich=true&auto_score=true",
        content=csv_text.encode("utf-8"),
        headers={"Content-Type": "text/csv"},
    )
    assert resp.status_code == 200
    summary = resp.json()
    assert summary["total_rows"] == 550
    assert summary["imported_count"] > 450
    assert summary["duplicate_count"] >= 25
    assert summary["invalid_or_incomplete_count"] >= 20
    assert summary["auto_enriched_count"] == summary["imported_count"]
    assert summary["auto_scored_count"] == summary["imported_count"]

    # 2. Retrieve High Fit leads
    high_fit_resp = client.get("/api/v1/leads?qualification_category=High%20Fit&limit=20")
    assert high_fit_resp.status_code == 200
    high_fit_leads = high_fit_resp.json()
    assert len(high_fit_leads) > 0
    assert all(lead["current_score"] >= 80 for lead in high_fit_leads)

    # 3. Inspect detail view (enrichments + latest score)
    first_id = high_fit_leads[0]["lead_id"]
    detail_resp = client.get(f"/api/v1/leads/{first_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["enrichments"]) >= 4
    assert detail["latest_score"] is not None
    assert detail["latest_score"]["total_score"] == detail["current_score"]

    # 4. Update lead status
    patch_resp = client.patch(
        f"/api/v1/leads/{first_id}/status",
        json={"status": "contacted", "note": "Assigned to SDR queue"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "contacted"

    # 5. Inspect rejected leads endpoint
    rej_resp = client.get("/api/v1/leads/rejected?limit=50")
    assert rej_resp.status_code == 200
    assert len(rej_resp.json()) >= 40
