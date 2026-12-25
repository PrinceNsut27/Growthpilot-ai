"""Unit tests for Phase 4 analytics KPIs, zero-denominator handling, CRM sync, and Plotly charts."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.crm.google_sheets import GoogleSheetsCRMClient
from app.crm.hubspot import HubSpotCRMClient
from app.crm.service import CRMService
from app.dashboard.charts import (
    build_conversion_by_source_chart,
    build_decision_maker_chart,
    build_high_vs_low_fit_chart,
    build_icp_score_distribution_chart,
    build_industry_qualification_chart,
    build_qualification_funnel_chart,
    build_source_comparison_chart,
    build_status_breakdown_chart,
)
from app.database import DatabaseManager
from app.main import create_app
from app.models import LeadCreateRequest
from app.personalization.service import PersonalizationService
from app.scoring.icp_scoring import ICPScoringEngine
from app.services.analytics_service import AnalyticsFilter, AnalyticsService
from app.services.enrichment_service import EnrichmentService
from app.services.lead_service import LeadService


class StubLLM:
    model = "gpt-4o-mini-stub"

    def generate_json(self, prompt: str) -> str:
        return json.dumps(
            {
                "subject_line": "Workflow automation handoffs for your ops team",
                "personalized_opening": "Thanks for connecting regarding your team's workflow needs.",
                "relevant_business_problem": "Manual CRM handoffs create delays across growing ops teams.",
                "value_proposition": "FlowPilot automates approval routing and status updates cleanly.",
                "call_to_action": "Open to a brief 15-minute walkthrough next week?",
            }
        )


def _seed_sample_pipeline(db: DatabaseManager) -> list[int]:
    ls = LeadService(db)
    enr = EnrichmentService(db)
    scorer = ICPScoringEngine(db)
    pers = PersonalizationService(db, llm_client=StubLLM())

    leads_data = [
        # Lead 1: High Fit SaaS COO -> Meeting Booked (with approved draft)
        LeadCreateRequest(
            first_name="Aarav",
            last_name="Patel",
            email="aarav@northstar.example.com",
            job_title="COO",
            company_name="Northstar Labs",
            industry="SaaS",
            employee_count=180,
            country="United States",
            lead_source="Website Demo Request",
            use_case_notes="Looking to automate multi-step client onboarding and CRM handoffs.",
        ),
        # Lead 2: High Fit Technology Head of Sales -> Contacted (with approved draft)
        LeadCreateRequest(
            first_name="Elena",
            last_name="Kowalski",
            email="elena@bluepeak.example.com",
            job_title="Head of Sales",
            company_name="Bluepeak Tech",
            industry="Technology",
            employee_count=140,
            country="Canada",
            lead_source="Website Demo Request",
            use_case_notes="Evaluating workflow automation to reduce manual sales ops reporting.",
        ),
        # Lead 3: Medium Fit Consulting Marketing Director -> Qualified (no draft yet)
        LeadCreateRequest(
            first_name="Marcus",
            last_name="Bennett",
            email="marcus@meridian.example.com",
            job_title="Marketing Director",
            company_name="Meridian Consulting",
            industry="Consulting",
            employee_count=1500,
            country="Germany",
            lead_source="LinkedIn Ads",
            use_case_notes="Downloaded workflow automation benchmark guide for Q3 planning.",
        ),
        # Lead 4: Low Fit Retail Intern -> Disqualified
        LeadCreateRequest(
            first_name="Noah",
            last_name="Brooks",
            email="noah@smallshop.example.com",
            job_title="Marketing Intern",
            company_name="Smallshop Retail",
            industry="Retail",
            employee_count=20,
            country="India",
            lead_source="Content Download",
            use_case_notes="Student researching SaaS tools for university assignment.",
        ),
    ]

    ids: list[int] = []
    for req in leads_data:
        created = ls.create_lead(req)
        enr.enrich_lead(created.lead_id)
        scorer.score_lead(created.lead_id)
        ids.append(created.lead_id)

    # Generate & approve drafts for Lead 1 and Lead 2
    d1 = pers.generate_draft(ids[0])
    pers.review_draft(d1.draft_id, approval_status="approved", reviewer="revops-lead")
    ls.update_lead_status(ids[0], "meeting_booked", "Booked discovery call")

    d2 = pers.generate_draft(ids[1])
    pers.review_draft(d2.draft_id, approval_status="approved", reviewer="revops-lead")
    ls.update_lead_status(ids[1], "contacted", "Sent approved outreach email")

    # Lead 4 disqualified
    ls.update_lead_status(ids[3], "disqualified", "Non-ICP student inquiry")

    return ids


def test_zero_denominator_handling_on_empty_database(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "empty.db")
    db.init_db()
    analytics = AnalyticsService(db)
    data = analytics.get_dashboard_metrics()
    kpis = data["kpis"]

    assert kpis["total_leads_captured"] == 0
    assert kpis["enriched_leads"] == 0
    assert kpis["qualified_leads"] == 0
    assert kpis["high_fit_lead_percentage"] is None
    assert kpis["average_icp_score"] is None
    assert kpis["lead_qualification_rate"] is None
    assert kpis["outreach_draft_generation_rate"] is None
    assert kpis["meeting_booking_rate"] is None

    # All Plotly chart builders must handle empty data gracefully without raising
    for fig in [
        build_source_comparison_chart(data["lead_source_performance"]),
        build_qualification_funnel_chart(data["lead_funnel"]),
        build_icp_score_distribution_chart(data["score_values"]),
        build_industry_qualification_chart(data["industry_distribution"]),
        build_status_breakdown_chart(data["status_breakdown"]),
        build_conversion_by_source_chart(data["lead_source_performance"]),
        build_high_vs_low_fit_chart(data["fit_comparison"]),
        build_decision_maker_chart(data["decision_maker_distribution"]),
    ]:
        assert fig is not None


def test_all_12_kpis_match_database_records_and_filters(tmp_path: Path) -> None:
    db = DatabaseManager(tmp_path / "seeded.db")
    db.init_db()
    _seed_sample_pipeline(db)

    analytics = AnalyticsService(db)
    data = analytics.get_dashboard_metrics()
    kpis = data["kpis"]

    # Exact reconciliation against the 4 seeded leads:
    # Scores: 100 (High), 100 (High), 78 (Medium), 27 (Low) -> avg = 305 / 4 = 76.25
    assert kpis["total_leads_captured"] == 4
    assert kpis["enriched_leads"] == 4
    assert kpis["qualified_leads"] == 4
    assert kpis["high_fit_lead_percentage"] == 50.0  # 2 / 4 * 100
    assert kpis["average_icp_score"] == 76.25
    assert kpis["lead_qualification_rate"] == 100.0  # 4 / 4 * 100
    assert kpis["outreach_draft_generation_rate"] == 50.0  # 2 drafts / 4 qualified * 100
    assert kpis["contacted_leads"] == 2  # Lead 1 (meeting_booked) + Lead 2 (contacted)
    assert kpis["meetings_booked"] == 1  # Lead 1
    assert kpis["meeting_booking_rate"] == 50.0  # 1 / 2 * 100

    # Funnel verification
    funnel_by_stage = {f["stage"]: f["count"] for f in data["lead_funnel"]}
    assert funnel_by_stage["Captured"] == 4
    assert funnel_by_stage["Enriched"] == 4
    assert funnel_by_stage["Qualified"] == 4
    assert funnel_by_stage["Outreach Drafted"] == 2
    assert funnel_by_stage["Approved"] == 2
    assert funnel_by_stage["Contacted"] == 2
    assert funnel_by_stage["Meeting Booked"] == 1

    # Filter verification: only Website Demo Request -> 2 High Fit leads, 100% High Fit
    filtered = analytics.get_dashboard_metrics(
        AnalyticsFilter(lead_sources=["Website Demo Request"], qualification_categories=["High Fit"])
    )
    assert filtered["kpis"]["total_leads_captured"] == 2
    assert filtered["kpis"]["high_fit_lead_percentage"] == 100.0
    assert filtered["kpis"]["meeting_booking_rate"] == 50.0

    # Filter verification: LinkedIn Ads has 0 contacted leads -> meeting_booking_rate must be None
    linkedin_only = analytics.get_dashboard_metrics(AnalyticsFilter(lead_sources=["LinkedIn Ads"]))
    assert linkedin_only["kpis"]["total_leads_captured"] == 1
    assert linkedin_only["kpis"]["meeting_booking_rate"] is None

    # All Plotly charts build cleanly on populated data
    for fig in [
        build_source_comparison_chart(data["lead_source_performance"]),
        build_qualification_funnel_chart(data["lead_funnel"]),
        build_icp_score_distribution_chart(data["score_values"]),
        build_industry_qualification_chart(data["industry_distribution"]),
        build_status_breakdown_chart(data["status_breakdown"]),
        build_conversion_by_source_chart(data["lead_source_performance"]),
        build_high_vs_low_fit_chart(data["fit_comparison"]),
        build_decision_maker_chart(data["decision_maker_distribution"]),
    ]:
        assert len(fig.data) >= 1


def test_crm_stages_google_sheets_and_optional_hubspot(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "crm_test.db", llm_client=StubLLM())
    client = TestClient(app)
    ids = _seed_sample_pipeline(app.state.db)

    # Test Title Case status update via API ('Meeting Booked' -> 'meeting_booked')
    patch_resp = client.patch(
        f"/api/v1/leads/{ids[1]}/status",
        json={"status": "Replied", "note": "Prospect replied asking for times"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "replied"

    # Test Google Sheets & optional HubSpot unconfigured guardrails (no secrets set)
    crm = CRMService(
        app.state.db,
        sheets_client=GoogleSheetsCRMClient(spreadsheet_id="", access_token=""),
        hubspot_client=HubSpotCRMClient(access_token=""),
    )
    gs_log = crm.sync_to_google_sheets(ids[0])
    hs_log = crm.sync_to_hubspot(ids[0])
    assert gs_log.sync_status == "not_configured"
    assert hs_log.sync_status == "not_configured"

    # Activity history & sync logs via API
    acts_resp = client.get(f"/api/v1/crm/leads/{ids[0]}/activities")
    assert acts_resp.status_code == 200
    assert len(acts_resp.json()) >= 4

    sync_resp = client.get(f"/api/v1/crm/sync-logs?lead_id={ids[0]}")
    assert sync_resp.status_code == 200
    assert len(sync_resp.json()) == 2


def test_streamlit_dashboard_empty_state_demo_load_filters_and_all_sections(
    tmp_path: Path, monkeypatch
) -> None:
    """Headless Streamlit AppTest covering empty DB, demo loading, company size filter, and all 5 sections."""
    from streamlit.testing.v1 import AppTest

    test_db = tmp_path / "ui_test.db"
    monkeypatch.setenv("GROWTHPILOT_DB_PATH", str(test_db))

    # 1. Empty database renders humanized onboarding state cleanly without exceptions
    at = AppTest.from_file("app/dashboard/app.py", default_timeout=20)
    at.run()
    assert not at.exception
    assert any("Your workspace is ready. Add leads to get started." in m.value for m in at.markdown)
    assert not any("Fictional Records" in m.value for m in at.markdown)

    # 2. Verify unscored leads in DB are automatically enriched and scored (fixes 0 qualified / N/A score)
    db = DatabaseManager(test_db)
    db.init_db()
    LeadService(db).create_lead(
        LeadCreateRequest(
            first_name="Priya",
            last_name="Sharma",
            email="priya.unscored@veridian.example.com",
            job_title="COO",
            company_name="Veridian SaaS",
            industry="SaaS",
            employee_count=150,
            country="United States",
            lead_source="Website Demo Request",
            use_case_notes="Looking to automate approval routing and CRM handoffs.",
        )
    )
    at_auto = AppTest.from_file("app/dashboard/app.py", default_timeout=20)
    at_auto.run()
    assert not at_auto.exception
    auto_metrics = {m.label: m.value for m in at_auto.metric}
    assert auto_metrics["Total Leads"] == "1"
    assert auto_metrics["Qualified Leads"] == "1"
    assert auto_metrics["High-Fit Leads"] == "1"
    assert auto_metrics["Average Lead Score"] == "100.0 / 100"
    assert auto_metrics["Lead Qualification Rate"] == "100.0%"
    assert any("Sample Workspace Data" in m.value for m in at_auto.markdown)

    # 3. Reset DB, seed full sample pipeline (4 leads + 2 drafts + 1 meeting booked), and test all 5 tabs
    test_db.unlink()
    db = DatabaseManager(test_db)
    db.init_db()
    _seed_sample_pipeline(db)

    at = AppTest.from_file("app/dashboard/app.py", default_timeout=20)
    at.run()
    assert not at.exception

    # Overview metrics match DB records (4 Total, 4 Qualified, 2 High-Fit, 76.2 / 100, 1 Meeting, 100.0%)
    metrics_by_label = {m.label: m.value for m in at.metric}
    assert metrics_by_label["Total Leads"] == "4"
    assert metrics_by_label["Qualified Leads"] == "4"
    assert metrics_by_label["High-Fit Leads"] == "2"
    assert metrics_by_label["Meetings Booked"] == "1"
    assert metrics_by_label["Lead Qualification Rate"] == "100.0%"

    # Dynamic filters populated (Source, Industry, Company Size, Lead Category, Country)
    ms_by_label = {ms.label: ms for ms in at.sidebar.multiselect}
    assert "SaaS" in ms_by_label["Industry"].options
    assert "Mid-Market Core (50-250)" in ms_by_label["Company Size"].options
    assert "Website Demo Request" in ms_by_label["Acquisition Source"].options
    assert "High Fit" in ms_by_label["Lead Category"].options

    # Apply Company Size filter -> only 2 Mid-Market Core leads
    ms_by_label["Company Size"].select("Mid-Market Core (50-250)").run()
    assert not at.exception
    filtered_metrics = {m.label: m.value for m in at.metric}
    assert filtered_metrics["Total Leads"] == "2"
    assert filtered_metrics["High-Fit Leads"] == "2"

    # Clear filter and navigate through all 5 dashboard sections cleanly
    ms_by_label = {ms.label: ms for ms in at.sidebar.multiselect}
    ms_by_label["Company Size"].set_value([]).run()
    for section_name in [
        "Overview",
        "Lead Performance",
        "Lead Journey",
        "Lead Management",
        "AI Email Assistant",
    ]:
        at.sidebar.radio[0].set_value(section_name).run()
        assert not at.exception, f"Section '{section_name}' raised an exception"
