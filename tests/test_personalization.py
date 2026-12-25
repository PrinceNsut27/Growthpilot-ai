"""Unit and integration tests for AI outreach personalization, validation, human approval, and n8n workflow integrity."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.personalization.prompt_builder import build_outreach_prompt
from app.personalization.validator import validate_outreach_response


class StubValidLLMClient:
    """Deterministic stub returning a clean, grounded 5-part outreach draft."""

    model = "gpt-4o-mini-stub"

    def generate_json(self, prompt: str) -> str:
        return json.dumps(
            {
                "subject_line": "Streamlining client onboarding workflows at Northstar Labs",
                "personalized_opening": (
                    "Thanks for requesting a walkthrough on automating multi-step client "
                    "onboarding and CRM handoffs for your team at Northstar Labs."
                ),
                "relevant_business_problem": (
                    "For mid-sized SaaS operations teams, manual handoffs between CRM stages "
                    "and onboarding checklists often create delays and inconsistent visibility."
                ),
                "value_proposition": (
                    "FlowPilot Software connects your CRM and internal workflow approvals so "
                    "repetitive operational steps run reliably without extra manual tracking."
                ),
                "call_to_action": (
                    "Would you be open to a brief 15-minute walkthrough next week to review "
                    "your current onboarding handoff process?"
                ),
            }
        )


class StubInvalidLLMClient:
    """Stub returning clichés and unsupported claims to verify validator blocks storage."""

    model = "gpt-4o-mini-stub"

    def generate_json(self, prompt: str) -> str:
        return json.dumps(
            {
                "subject_line": "Revolutionary 10x ROI for your team!",
                "personalized_opening": (
                    "I hope this email finds you well. Congratulations on your recent Series B funding!"
                ),
                "relevant_business_problem": "Manual work slows down synergy.",
                "value_proposition": "Our #1 platform is guaranteed to save 50% of your time.",
                "call_to_action": "Let's circle back tomorrow.",
            }
        )


def test_prompt_builder_includes_all_required_context() -> None:
    lead = {
        "first_name": "Aarav",
        "last_name": "Patel",
        "job_title": "COO",
        "decision_maker_category": "Executive Decision Maker",
        "company_name": "Northstar Labs",
        "industry": "SaaS",
        "employee_count": 180,
        "company_size_band": "Mid-Market Core (50-250)",
        "country": "United States",
        "lead_source": "Website Demo Request",
        "use_case_notes": "Automating multi-step client onboarding and CRM handoffs.",
        "current_score": 100,
        "qualification_category": "High Fit",
        "score_explanation": "High Fit (100/100): Core SaaS ICP, mid-market, COO.",
    }
    prompt = build_outreach_prompt(lead)
    for expected in [
        "COO",
        "SaaS",
        "180 employees (Mid-Market Core (50-250))",
        "Automating multi-step client onboarding",
        "100/100 (High Fit)",
        "Core SaaS ICP, mid-market, COO",
    ]:
        assert expected in prompt


def test_validator_accepts_clean_five_part_draft() -> None:
    raw = StubValidLLMClient().generate_json("unused")
    result = validate_outreach_response(raw)
    assert result.is_valid is True
    assert result.violations == []
    assert set(result.parsed.keys()) == {
        "subject_line",
        "personalized_opening",
        "relevant_business_problem",
        "value_proposition",
        "call_to_action",
    }


def test_validator_rejects_cliches_and_unsupported_claims() -> None:
    raw = StubInvalidLLMClient().generate_json("unused")
    result = validate_outreach_response(raw)
    assert result.is_valid is False
    joined = " | ".join(result.violations).lower()
    assert "hope this email finds you well" in joined
    assert "fabricated company achievement" in joined
    assert "unsupported percentage claim" in joined
    assert "unsupported multiplier claim" in joined
    assert "unsupported guarantee claim" in joined


def test_personalization_api_and_human_approval_gate(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "phase3.db", llm_client=StubValidLLMClient())
    client = TestClient(app)

    create_resp = client.post(
        "/api/v1/leads?auto_enrich=true&auto_score=true",
        json={
            "first_name": "Aarav",
            "last_name": "Patel",
            "email": "aarav.patel@northstarlabs.example.com",
            "job_title": "COO",
            "company_name": "Northstar Labs",
            "industry": "SaaS",
            "employee_count": 180,
            "country": "United States",
            "lead_source": "Website Demo Request",
            "use_case_notes": "Looking to automate multi-step client onboarding and CRM handoffs.",
            "is_synthetic": True,
        },
    )
    assert create_resp.status_code == 201
    lead_id = create_resp.json()["lead_id"]

    gen_resp = client.post("/api/v1/personalization/generate", json={"lead_id": lead_id})
    assert gen_resp.status_code == 201
    draft = gen_resp.json()
    assert draft["approval_status"] == "pending_review"
    assert draft["validation_passed"] is True
    assert "Northstar Labs" in draft["prompt_text"]
    assert draft["subject_line"]
    assert draft["personalized_opening"]
    assert draft["relevant_business_problem"]
    assert draft["value_proposition"]
    assert draft["call_to_action"]

    # Edit draft content before approval
    edit_resp = client.patch(
        f"/api/v1/personalization/drafts/{draft['draft_id']}",
        json={
            "subject_line": "Quick walkthrough on onboarding handoffs at Northstar Labs",
            "full_email_body": "Hi Aarav,\n\nEdited concise draft ready for final approval.",
        },
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["approval_status"] == "pending_review"
    assert edit_resp.json()["subject_line"].startswith("Quick walkthrough")

    # Human approval required before sending
    approve_resp = client.patch(
        f"/api/v1/personalization/drafts/{draft['draft_id']}/approval",
        json={
            "approval_status": "approved",
            "reviewer": "growth-ops-lead",
            "notes": "Verified tone and groundedness; cleared for SDR send.",
        },
    )
    assert approve_resp.status_code == 200
    approved = approve_resp.json()
    assert approved["approval_status"] == "approved"
    assert approved["approved_by"] == "growth-ops-lead"
    assert approved["approved_at"] is not None


def test_personalization_rejects_invalid_llm_output_before_saving(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "phase3_invalid.db", llm_client=StubInvalidLLMClient())
    client = TestClient(app)

    lead_id = client.post(
        "/api/v1/leads",
        json={
            "first_name": "Elena",
            "last_name": "Kowalski",
            "email": "elena.kowalski@bluepeak.example.com",
            "job_title": "Head of Sales",
            "company_name": "Bluepeak Systems",
            "industry": "SaaS",
            "employee_count": 140,
            "country": "United States",
        },
    ).json()["lead_id"]

    gen_resp = client.post("/api/v1/personalization/generate", json={"lead_id": lead_id})
    assert gen_resp.status_code == 422
    assert len(gen_resp.json()["detail"]["violations"]) >= 3

    # Verify nothing invalid was persisted
    drafts = client.get(f"/api/v1/personalization/drafts?lead_id={lead_id}").json()
    assert drafts == []


def test_simulated_n8n_workflow_end_to_end_with_synthetic_lead(tmp_path: Path) -> None:
    """Simulates the exact HTTP call sequence executed by workflows/growthpilot_lead_automation.json."""
    app = create_app(db_path=tmp_path / "phase3_n8n_sim.db", llm_client=StubValidLLMClient())
    client = TestClient(app)

    synthetic_lead = {
        "first_name": "Marcus",
        "last_name": "Bennett",
        "email": "marcus.bennett@northstarlabs.example.com",
        "job_title": "Revenue Operations Manager",
        "company_name": "Northstar Labs",
        "industry": "SaaS",
        "employee_count": 210,
        "country": "United States",
        "lead_source": "Website Demo Request",
        "use_case_notes": "Evaluating workflow automation to reduce manual sales ops reporting.",
        "is_synthetic": True,
    }

    # Step 4: Check duplicate (empty)
    dup_check = client.get(f"/api/v1/leads?email={synthetic_lead['email']}")
    assert dup_check.status_code == 200
    assert dup_check.json() == []

    # Step 6: Create lead
    created = client.post("/api/v1/leads", json=synthetic_lead)
    assert created.status_code == 201
    lead_id = created.json()["lead_id"]

    # Step 7 & 8: Enrich & Score
    enriched = client.post(f"/api/v1/leads/{lead_id}/enrich")
    assert enriched.status_code == 200
    scored = client.post(f"/api/v1/leads/{lead_id}/score")
    assert scored.status_code == 200
    assert scored.json()["qualification_category"] == "High Fit"

    # Step 9: Generate personalized outreach draft
    draft = client.post("/api/v1/personalization/generate", json={"lead_id": lead_id})
    assert draft.status_code == 201
    assert draft.json()["approval_status"] == "pending_review"

    # Step 13: Record workflow success log
    log_resp = client.post(
        "/api/v1/workflows/logs",
        json={
            "execution_id": "sim-exec-001",
            "lead_id": lead_id,
            "raw_email": synthetic_lead["email"],
            "step_name": "complete_workflow",
            "status": "succeeded",
            "metadata": {"draft_id": draft.json()["draft_id"]},
        },
    )
    assert log_resp.status_code == 201

    # Second run for same email: duplicate check finds lead -> log skipped_duplicate
    dup_check_2 = client.get(f"/api/v1/leads?email={synthetic_lead['email']}")
    assert len(dup_check_2.json()) == 1
    skip_log = client.post(
        "/api/v1/workflows/logs",
        json={
            "execution_id": "sim-exec-002",
            "raw_email": synthetic_lead["email"],
            "step_name": "check_duplicate",
            "status": "skipped_duplicate",
        },
    )
    assert skip_log.status_code == 201

    logs = client.get("/api/v1/workflows/logs").json()
    assert len(logs) == 2


def test_n8n_workflow_json_structure_and_security() -> None:
    workflow_path = (
        Path(__file__).resolve().parent.parent / "workflows" / "lead_automation.json"
    )
    raw_text = workflow_path.read_text(encoding="utf-8")
    assert "sk-" not in raw_text, "Workflow JSON must not contain hardcoded OpenAI keys"

    wf = json.loads(raw_text)
    node_names = {n["name"] for n in wf["nodes"]}
    assert len(node_names) >= 14

    # Verify every connection target exists as a node
    for src, conn_map in wf["connections"].items():
        assert src in node_names, f"Source node missing: {src}"
        for branch_list in conn_map.get("main", []):
            for edge in branch_list:
                assert edge["node"] in node_names, f"Target node missing: {edge['node']}"

    # Verify retry policies on critical HTTP nodes
    http_nodes = [n for n in wf["nodes"] if n["name"].startswith(("4. ", "6. ", "7. ", "8. ", "9. "))]
    assert all(n.get("retryOnFail") is True and n.get("maxTries", 0) >= 3 for n in http_nodes)
