"""Unit tests for the configurable 100-point ICP lead scoring engine."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from app.database import DatabaseManager
from app.models import LeadCreateRequest
from app.scoring.icp_scoring import ICPScoringEngine, load_scoring_config
from app.services.lead_service import LeadService


@pytest.fixture()
def temp_db(tmp_path: Path) -> DatabaseManager:
    db = DatabaseManager(tmp_path / "test_scoring.db")
    db.init_db()
    return db


def test_sample_high_fit_lead_score() -> None:
    engine = ICPScoringEngine()
    sample_high = {
        "industry": "SaaS",
        "employee_count": 180,
        "job_title": "COO",
        "country": "United States",
        "lead_source": "Website Demo Request",
        "use_case_notes": "Looking to automate multi-step client onboarding and CRM handoffs.",
    }
    result = engine.score_lead_dict(sample_high)

    assert result["industry_fit_score"] == 25
    assert result["company_size_fit_score"] == 20
    assert result["job_role_fit_score"] == 25
    assert result["geographic_fit_score"] == 10
    assert result["use_case_fit_score"] == 20
    assert result["total_score"] == 100
    assert result["qualification_category"] == "High Fit"
    assert "High Fit (100/100)" in result["score_explanation"]


def test_sample_medium_fit_lead_score() -> None:
    engine = ICPScoringEngine()
    sample_medium = {
        "industry": "Consulting",
        "employee_count": 1500,
        "job_title": "Marketing Director",
        "country": "Germany",
        "lead_source": "LinkedIn Ads",
        "use_case_notes": "Downloaded workflow automation benchmark guide for Q3 planning.",
    }
    result = engine.score_lead_dict(sample_medium)

    assert result["industry_fit_score"] == 22
    assert result["company_size_fit_score"] == 10
    assert result["job_role_fit_score"] == 22
    assert result["geographic_fit_score"] == 8
    assert result["use_case_fit_score"] == 16
    assert result["total_score"] == 78
    assert result["qualification_category"] == "Medium Fit"


def test_sample_low_fit_lead_score() -> None:
    engine = ICPScoringEngine()
    sample_low = {
        "industry": "Retail",
        "employee_count": 20,
        "job_title": "Marketing Intern",
        "country": "India",
        "lead_source": "Content Download",
        "use_case_notes": "Student researching SaaS tools for university assignment.",
    }
    result = engine.score_lead_dict(sample_low)

    assert result["industry_fit_score"] == 6
    assert result["company_size_fit_score"] == 6
    assert result["job_role_fit_score"] == 4
    assert result["geographic_fit_score"] == 6
    assert result["use_case_fit_score"] == 5
    assert result["total_score"] == 27
    assert result["qualification_category"] == "Low Fit"


def test_configurable_scoring_rules_and_weight_validation() -> None:
    custom_cfg = copy.deepcopy(load_scoring_config())
    custom_cfg["thresholds"]["high_fit_min"] = 90
    custom_cfg["thresholds"]["medium_fit_min"] = 70

    engine = ICPScoringEngine(config=custom_cfg)
    sample = {
        "industry": "IT Services",
        "employee_count": 300,
        "job_title": "Growth Manager",
        "country": "United Kingdom",
        "lead_source": "Webinar",
        "use_case_notes": "Attended webinar on scaling RevOps without adding headcount.",
    }
    # 23 + 18 + 22 + 10 + 17 = 90 -> High Fit with custom threshold 90
    result = engine.score_lead_dict(sample)
    assert result["total_score"] == 90
    assert result["qualification_category"] == "High Fit"

    # Invalid weight sum must raise ValueError
    bad_cfg = copy.deepcopy(custom_cfg)
    bad_cfg["weights"]["industry_fit"] = 30  # Sum becomes 105
    with pytest.raises(ValueError, match="sum to 100"):
        ICPScoringEngine(config=bad_cfg)


def test_persisted_scoring_and_auto_enrichment(temp_db: DatabaseManager) -> None:
    lead_service = LeadService(temp_db)
    scoring_engine = ICPScoringEngine(db=temp_db)

    created = lead_service.create_lead(
        LeadCreateRequest(
            first_name="Liam",
            last_name="Brooks",
            email="liam.brooks@stratoscloud.example.com",
            job_title="Head of Sales",
            company_name="Stratos Cloud",
            industry="Technology",
            employee_count=120,
            country="Canada",
            lead_source="Website Demo Request",
            use_case_notes="Need automated approval routing across finance and operations teams.",
        )
    )

    score_resp = scoring_engine.score_lead(created.lead_id)
    assert score_resp.score_id is not None
    assert score_resp.total_score == 100
    assert score_resp.qualification_category == "High Fit"
    assert score_resp.qualified_at

    detail = lead_service.get_lead_detail(created.lead_id)
    assert detail is not None
    assert detail.status == "qualified"
    assert detail.current_score == 100
    assert detail.qualification_category == "High Fit"
    assert detail.latest_score is not None
    assert detail.latest_score.total_score == 100
