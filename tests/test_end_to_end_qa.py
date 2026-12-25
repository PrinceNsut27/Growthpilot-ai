"""End-to-end integration and QA regression tests for GrowthPilot AI (Phase 5)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.personalization.openai_client import OpenAIGenerationError
from app.scoring.icp_scoring import ICPScoringEngine, load_scoring_config
from app.services.analytics_service import AnalyticsService


class StubValidLLM:
    model = "gpt-4o-mini-stub"

    def generate_json(self, prompt: str) -> str:
        return json.dumps(
            {
                "subject_line": "Automating RevOps handoffs at Stratos Labs",
                "personalized_opening": "Thanks for requesting a walkthrough on automating manual sales ops handoffs.",
                "relevant_business_problem": "Growing SaaS teams often lose time reconciling CRM updates and internal approvals manually.",
                "value_proposition": "FlowPilot connects CRM triggers and internal approvals so ops teams maintain clean visibility.",
                "call_to_action": "Would a brief 15-minute walkthrough next week be useful?",
            }
        )


class StubFailingLLM:
    model = "gpt-4o-mini-stub"

    def generate_json(self, prompt: str) -> str:
        raise OpenAIGenerationError("Simulated OpenAI 502 upstream failure after 3 retries")


def test_full_10_step_e2e_journey_and_analytics_reconciliation(tmp_path: Path) -> None:
    """Covers the complete Phase 5 E2E flow from CSV upload through CRM stage update & KPI check."""
    app = create_app(db_path=tmp_path / "e2e_full.db", llm_client=StubValidLLM())
    client = TestClient(app)

    # 1. Upload CSV containing valid, duplicate, missing-field, bad-email, and bad-size rows
    csv_payload = "\n".join(
        [
            "external_lead_id,first_name,last_name,email,job_title,company_name,company_domain,industry,employee_count,country,lead_source,use_case_notes,is_synthetic",
            "E2E-1,Aarav,Patel,aarav.e2e@stratoslabs.example.com,COO,stratos labs inc.,,saas,180,USA,Website Demo Request,Looking to automate multi-step client onboarding and CRM handoffs.,true",
            "E2E-2,Elena,Kowalski,elena.e2e@bluepeak.example.com,Head of Sales,Bluepeak Services,,IT Services,-45,UK,LinkedIn Ads,Evaluating workflow automation to reduce manual sales ops reporting.,true",
            "E2E-3,Aarav,Patel,AARAV.E2E@STRATOSLABS.EXAMPLE.COM,COO,Stratos Labs,,SaaS,180,USA,Website Demo Request,Duplicate row,true",
            "E2E-4,Broken,Email,not-a-valid-email,COO,Broken Corp,,SaaS,100,USA,Webinar,,true",
            "E2E-5,,MissingFirst,missing.first@test.example.com,COO,Missing Corp,,SaaS,100,USA,Webinar,,true",
        ]
    )

    import_resp = client.post(
        "/api/v1/leads/import?auto_enrich=false&auto_score=false",
        content=csv_payload.encode("utf-8"),
        headers={"Content-Type": "text/csv"},
    )
    assert import_resp.status_code == 200
    summary = import_resp.json()
    assert summary["total_rows"] == 5
    assert summary["imported_count"] == 2
    assert summary["duplicate_count"] == 1
    assert summary["invalid_or_incomplete_count"] == 2

    # 2. Verify stored valid leads and rejected audit records
    leads = client.get("/api/v1/leads").json()
    assert len(leads) == 2
    rejected = client.get("/api/v1/leads/rejected").json()
    assert len(rejected) == 3

    lead_by_email = {r["email"]: r for r in leads}
    lead_1_id = lead_by_email["aarav.e2e@stratoslabs.example.com"]["lead_id"]
    lead_2_id = lead_by_email["elena.e2e@bluepeak.example.com"]["lead_id"]

    # Incorrect negative employee_count (-45) must be gracefully stored as None
    assert lead_by_email["elena.e2e@bluepeak.example.com"]["employee_count"] is None

    # 3. Enrich leads
    enr_1 = client.post(f"/api/v1/leads/{lead_1_id}/enrich")
    enr_2 = client.post(f"/api/v1/leads/{lead_2_id}/enrich")
    assert enr_1.status_code == 200 and enr_2.status_code == 200
    assert enr_1.json()["company_size_band"] == "Mid-Market Core (50-250)"
    assert "employee_count" in enr_2.json()["missing_fields"]

    # 4. Calculate ICP scores
    sc_1 = client.post(f"/api/v1/leads/{lead_1_id}/score").json()
    sc_2 = client.post(f"/api/v1/leads/{lead_2_id}/score").json()
    assert sc_1["total_score"] == 100
    assert sc_1["qualification_category"] == "High Fit"
    assert sc_2["qualification_category"] in {"Medium Fit", "High Fit"}

    # 5. Generate AI outreach draft (saved as pending_review)
    draft_resp = client.post("/api/v1/personalization/generate", json={"lead_id": lead_1_id})
    assert draft_resp.status_code == 201
    draft_id = draft_resp.json()["draft_id"]
    assert draft_resp.json()["approval_status"] == "pending_review"

    # Human approval gate
    approve_resp = client.patch(
        f"/api/v1/personalization/drafts/{draft_id}/approval",
        json={"approval_status": "approved", "reviewer": "qa-lead"},
    )
    assert approve_resp.status_code == 200

    # 6. Simulate n8n workflow execution log (success + failure scenario)
    wf_ok = client.post(
        "/api/v1/workflows/logs",
        json={
            "execution_id": "e2e-n8n-001",
            "lead_id": lead_1_id,
            "raw_email": "aarav.e2e@stratoslabs.example.com",
            "step_name": "complete_workflow",
            "status": "succeeded",
        },
    )
    wf_fail = client.post(
        "/api/v1/workflows/logs",
        json={
            "execution_id": "e2e-n8n-002",
            "raw_email": "timeout@example.com",
            "step_name": "generate_draft",
            "status": "failed",
            "retry_count": 3,
            "error_message": "Simulated upstream timeout after 3 retries",
        },
    )
    assert wf_ok.status_code == 201 and wf_fail.status_code == 201

    # 7. Trigger CRM sync (unconfigured locally -> safely logs 'not_configured')
    gs_sync = client.post(f"/api/v1/crm/leads/{lead_1_id}/sync/google-sheets")
    assert gs_sync.status_code == 200
    assert gs_sync.json()["sync_status"] == "not_configured"

    # 8. Review initial dashboard analytics before contacting anyone
    analytics = AnalyticsService(app.state.db)
    before = analytics.get_dashboard_metrics()["kpis"]
    assert before["total_leads_captured"] == 2
    assert before["qualified_leads"] == 2
    assert before["outreach_draft_generation_rate"] == 50.0  # 1 draft / 2 qualified
    assert before["meeting_booking_rate"] is None  # 0 contacted -> None

    # 9. Change lead statuses (Lead 1 -> Meeting Booked, Lead 2 -> Contacted)
    assert (
        client.patch(
            f"/api/v1/leads/{lead_1_id}/status",
            json={"status": "Meeting Booked", "note": "Demo scheduled"},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/leads/{lead_2_id}/status",
            json={"status": "Contacted", "note": "Initial outreach sent"},
        ).status_code
        == 200
    )

    # 10. Verify analytics update accurately after status changes
    after = analytics.get_dashboard_metrics()["kpis"]
    assert after["contacted_leads"] == 2
    assert after["meetings_booked"] == 1
    assert after["meeting_booking_rate"] == 50.0  # 1 / 2 * 100


def test_qa_api_security_and_failure_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify API key guard, missing OpenAI key (503), OpenAI upstream failure (502), and 404/400."""
    # A. API key enforcement
    monkeypatch.setenv("GROWTHPILOT_API_KEY", "qa-secret-token")
    app = create_app(db_path=tmp_path / "qa_sec.db", llm_client=StubFailingLLM())
    client = TestClient(app)

    assert client.get("/health").status_code == 200  # Health endpoint stays accessible
    assert client.get("/api/v1/leads").status_code == 401
    assert client.get("/api/v1/leads", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/api/v1/leads", headers={"X-API-Key": "qa-secret-token"}).status_code == 200

    headers = {"X-API-Key": "qa-secret-token"}
    # Empty CSV rejected cleanly with 400
    assert client.post("/api/v1/leads/import", content=b"", headers=headers).status_code == 400
    # Non-existent lead returns 404
    assert client.get("/api/v1/leads/99999", headers=headers).status_code == 404
    assert client.post("/api/v1/leads/99999/score", headers=headers).status_code == 404

    # B. Upstream AI generation failure returns 502 cleanly
    created_id = client.post(
        "/api/v1/leads",
        headers=headers,
        json={
            "first_name": "Clara",
            "email": "clara@cobalt.example.com",
            "company_name": "Cobalt Systems",
        },
    ).json()["lead_id"]
    ai_fail = client.post(
        "/api/v1/personalization/generate",
        headers=headers,
        json={"lead_id": created_id},
    )
    assert ai_fail.status_code == 502

    # C. Missing OPENAI_API_KEY returns 503 cleanly (not 500)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GROWTHPILOT_API_KEY", raising=False)
    app_no_key = create_app(db_path=tmp_path / "qa_nokey.db", llm_client=None)
    client_no_key = TestClient(app_no_key)
    lid = client_no_key.post(
        "/api/v1/leads",
        json={"first_name": "Owen", "email": "owen@helios.example.com", "company_name": "Helios"},
    ).json()["lead_id"]
    resp_503 = client_no_key.post("/api/v1/personalization/generate", json={"lead_id": lid})
    assert resp_503.status_code == 503


def test_qa_database_error_and_invalid_icp_config(tmp_path: Path) -> None:
    """Verify invalid ICP weights are rejected and DB failures don't leak tracebacks."""
    bad_cfg = load_scoring_config()
    bad_cfg["weights"]["geographic_fit"] = 50  # Total becomes 140 != 100
    with pytest.raises(ValueError, match="sum to 100"):
        ICPScoringEngine(config=bad_cfg)

    # Point DB to a directory path to force sqlite operational error
    bad_db_dir = tmp_path / "not_a_db_file"
    bad_db_dir.mkdir()
    app = create_app(db_path=tmp_path / "valid_then_broken.db")
    app.state.db.db_path = bad_db_dir  # Break DB path post-init
    client = TestClient(app, raise_server_exceptions=False)
    resp = client.get("/api/v1/leads")
    assert resp.status_code == 500
    assert "Internal server error" in resp.json()["detail"]
    assert "Traceback" not in resp.text
