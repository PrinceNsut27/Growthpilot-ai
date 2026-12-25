"""Personalization orchestration service: prompt building, OpenAI generation, validation, storage, and human approval."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.database import DatabaseManager
from app.models import OutreachDraftResponse
from app.personalization.openai_client import LLMClientProtocol, OpenAIOutreachClient
from app.personalization.prompt_builder import PROMPT_VERSION, build_outreach_prompt
from app.personalization.validator import validate_outreach_response
from app.scoring.icp_scoring import ICPScoringEngine

logger = logging.getLogger(__name__)


class DraftValidationFailedError(ValueError):
    """Raised when an AI-generated outreach draft fails safety/quality validation."""

    def __init__(self, violations: list[str]) -> None:
        self.violations = violations
        super().__init__("Generated outreach draft failed validation: " + "; ".join(violations))


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def render_email_body(parsed: dict[str, str], first_name: str) -> str:
    greeting = f"Hi {first_name}," if first_name else "Hi there,"
    return (
        f"{greeting}\n\n"
        f"{parsed['personalized_opening']}\n\n"
        f"{parsed['relevant_business_problem']}\n\n"
        f"{parsed['value_proposition']}\n\n"
        f"{parsed['call_to_action']}\n\n"
        f"Best regards,\nFlowPilot Software Team"
    )


class PersonalizationService:
    """Generates, validates, persists, and manages human approval for outreach drafts."""

    def __init__(
        self,
        db: DatabaseManager,
        llm_client: LLMClientProtocol | None = None,
    ) -> None:
        self.db = db
        self.llm_client = llm_client or OpenAIOutreachClient()

    def _row_to_response(self, row: Any) -> OutreachDraftResponse:
        return OutreachDraftResponse(
            draft_id=row["draft_id"],
            lead_id=row["lead_id"],
            model_used=row["model_used"],
            prompt_version=row["prompt_version"],
            prompt_text=row["prompt_text"],
            subject_line=row["subject_line"],
            personalized_opening=row["personalized_opening"],
            relevant_business_problem=row["relevant_business_problem"],
            value_proposition=row["value_proposition"],
            call_to_action=row["call_to_action"],
            full_email_body=row["full_email_body"],
            validation_passed=bool(row["validation_passed"]),
            validation_notes=json.loads(row["validation_notes_json"] or "[]"),
            approval_status=row["approval_status"],
            approved_by=row["approved_by"],
            approval_notes=row["approval_notes"],
            approved_at=row["approved_at"],
            created_at=row["created_at"],
        )

    def generate_draft(
        self,
        lead_id: int,
        *,
        auto_score_if_missing: bool = True,
    ) -> OutreachDraftResponse:
        """Generate and validate a personalized email draft for a lead, pending human approval."""
        with self.db.connection() as conn:
            lead_row = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            if not lead_row:
                raise LookupError(f"Lead {lead_id} not found")
            needs_score = auto_score_if_missing and lead_row["current_score"] is None

        if needs_score:
            ICPScoringEngine(self.db).score_lead(lead_id, auto_enrich=True)

        with self.db.connection() as conn:
            lead_row = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            assert lead_row is not None
            lead_dict = dict(lead_row)

        prompt_text = build_outreach_prompt(lead_dict)
        raw_output = self.llm_client.generate_json(prompt_text)

        validation = validate_outreach_response(
            raw_output,
            allowed_source_text=lead_dict.get("use_case_notes", ""),
        )
        if not validation.is_valid:
            logger.warning(
                "Outreach draft for lead_id=%s rejected by validator: %s",
                lead_id,
                validation.violations,
            )
            raise DraftValidationFailedError(validation.violations)

        parsed = validation.parsed
        full_body = render_email_body(parsed, lead_dict.get("first_name", ""))
        now = utc_now_iso()

        with self.db.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO ai_personalizations (
                    lead_id, model_used, prompt_version, prompt_text, raw_response_text,
                    subject_line, personalized_opening, relevant_business_problem,
                    value_proposition, call_to_action, full_email_body,
                    validation_passed, validation_notes_json, approval_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, '[]', 'pending_review', ?)
                """,
                (
                    lead_id,
                    getattr(self.llm_client, "model", "unknown"),
                    PROMPT_VERSION,
                    prompt_text,
                    raw_output,
                    parsed["subject_line"],
                    parsed["personalized_opening"],
                    parsed["relevant_business_problem"],
                    parsed["value_proposition"],
                    parsed["call_to_action"],
                    full_body,
                    now,
                ),
            )
            draft_id = int(cur.lastrowid)
            if lead_dict.get("status") in {"new", "enriched", "qualified"}:
                conn.execute(
                    "UPDATE leads SET status = 'outreach_drafted', updated_at = ? WHERE lead_id = ?",
                    (now, lead_id),
                )
            conn.execute(
                """
                INSERT INTO lead_activities (lead_id, activity_type, activity_source, metadata_json, occurred_at)
                VALUES (?, 'outreach_draft_generated', 'ai_personalization', ?, ?)
                """,
                (
                    lead_id,
                    json.dumps({"draft_id": draft_id, "approval_status": "pending_review"}),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM ai_personalizations WHERE draft_id = ?", (draft_id,)
            ).fetchone()

        logger.info("Saved validated outreach draft_id=%s for lead_id=%s (pending_review)", draft_id, lead_id)
        return self._row_to_response(row)

    def get_draft(self, draft_id: int) -> OutreachDraftResponse | None:
        with self.db.connection() as conn:
            row = conn.execute(
                "SELECT * FROM ai_personalizations WHERE draft_id = ?", (draft_id,)
            ).fetchone()
        return self._row_to_response(row) if row else None

    def list_drafts(
        self,
        *,
        lead_id: int | None = None,
        approval_status: str | None = None,
        limit: int = 100,
    ) -> list[OutreachDraftResponse]:
        clauses: list[str] = []
        params: list[Any] = []
        if lead_id is not None:
            clauses.append("lead_id = ?")
            params.append(lead_id)
        if approval_status:
            clauses.append("approval_status = ?")
            params.append(approval_status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM ai_personalizations {where_sql} ORDER BY draft_id DESC LIMIT ?"
        params.append(limit)
        with self.db.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_response(r) for r in rows]

    def review_draft(
        self,
        draft_id: int,
        *,
        approval_status: str,
        reviewer: str,
        notes: str | None = None,
    ) -> OutreachDraftResponse | None:
        """Human-in-the-loop approval gate before any outreach email can be sent."""
        if approval_status not in {"approved", "rejected"}:
            raise ValueError("approval_status must be 'approved' or 'rejected'")
        now = utc_now_iso()
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT lead_id FROM ai_personalizations WHERE draft_id = ?", (draft_id,)
            ).fetchone()
            if not existing:
                return None
            conn.execute(
                """
                UPDATE ai_personalizations
                SET approval_status = ?, approved_by = ?, approval_notes = ?, approved_at = ?
                WHERE draft_id = ?
                """,
                (approval_status, reviewer.strip(), notes or "", now, draft_id),
            )
            if approval_status == "approved":
                conn.execute(
                    """
                    UPDATE leads
                    SET status = 'approved', updated_at = ?
                    WHERE lead_id = ? AND status IN ('new', 'enriched', 'qualified', 'outreach_drafted')
                    """,
                    (now, existing["lead_id"]),
                )
            conn.execute(
                """
                INSERT INTO lead_activities (lead_id, activity_type, activity_source, metadata_json, occurred_at)
                VALUES (?, 'outreach_draft_reviewed', 'human_review', ?, ?)
                """,
                (
                    existing["lead_id"],
                    json.dumps(
                        {
                            "draft_id": draft_id,
                            "approval_status": approval_status,
                            "reviewer": reviewer.strip(),
                        }
                    ),
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM ai_personalizations WHERE draft_id = ?", (draft_id,)
            ).fetchone()
        logger.info("Draft %s reviewed as '%s' by %s", draft_id, approval_status, reviewer)
        return self._row_to_response(row)

    def edit_draft_content(
        self,
        draft_id: int,
        *,
        subject_line: str,
        full_email_body: str,
    ) -> OutreachDraftResponse | None:
        """Allow human editing of a draft subject line and email body while keeping review status."""
        now = utc_now_iso()
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT lead_id FROM ai_personalizations WHERE draft_id = ?", (draft_id,)
            ).fetchone()
            if not existing:
                return None
            conn.execute(
                """
                UPDATE ai_personalizations
                SET subject_line = ?, full_email_body = ?, approval_status = 'pending_review'
                WHERE draft_id = ?
                """,
                (subject_line.strip(), full_email_body.strip(), draft_id),
            )
            conn.execute(
                """
                INSERT INTO lead_activities (lead_id, activity_type, activity_source, metadata_json, occurred_at)
                VALUES (?, 'outreach_draft_edited', 'human_review', ?, ?)
                """,
                (existing["lead_id"], json.dumps({"draft_id": draft_id}), now),
            )
            row = conn.execute(
                "SELECT * FROM ai_personalizations WHERE draft_id = ?", (draft_id,)
            ).fetchone()
        logger.info("Draft %s edited and set to pending_review", draft_id)
        return self._row_to_response(row)
