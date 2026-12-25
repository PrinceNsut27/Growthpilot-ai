"""Pydantic data models for GrowthPilot AI API requests and responses."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

LeadStatus = Literal[
    "new",
    "enriched",
    "qualified",
    "outreach_drafted",
    "approved",
    "contacted",
    "replied",
    "meeting_booked",
    "disqualified",
    "converted",
]

CRM_STAGE_ORDER: list[str] = [
    "new",
    "enriched",
    "qualified",
    "outreach_drafted",
    "approved",
    "contacted",
    "replied",
    "meeting_booked",
    "disqualified",
]

CRM_STAGE_LABELS: dict[str, str] = {
    "new": "New",
    "enriched": "Enriched",
    "qualified": "Qualified",
    "outreach_drafted": "Outreach Drafted",
    "approved": "Approved",
    "contacted": "Contacted",
    "replied": "Replied",
    "meeting_booked": "Meeting Booked",
    "disqualified": "Disqualified",
    "converted": "Converted",
}


def normalize_lead_status(value: str) -> str:
    """Normalize either Title Case ('Meeting Booked') or snake_case ('meeting_booked')."""
    return value.strip().lower().replace(" ", "_").replace("-", "_")


class LeadCreateRequest(BaseModel):
    """Inbound payload for creating a single B2B lead via API."""

    external_lead_id: str | None = Field(default=None, max_length=100)
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default="", max_length=100)
    email: str | None = Field(default=None, max_length=254)
    job_title: str | None = Field(default=None, max_length=150)
    company_name: str | None = Field(default=None, max_length=200)
    company_domain: str | None = Field(default=None, max_length=200)
    industry: str | None = Field(default=None, max_length=120)
    employee_count: int | str | None = None
    country: str | None = Field(default=None, max_length=100)
    lead_source: str | None = Field(default="API Submission", max_length=120)
    use_case_notes: str | None = Field(default="", max_length=2000)
    is_synthetic: bool = True


class LeadStatusUpdateRequest(BaseModel):
    """Payload to transition a lead's operational CRM stage."""

    status: LeadStatus
    note: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def _normalize_status(cls, value: Any) -> Any:
        if isinstance(value, str):
            return normalize_lead_status(value)
        return value


class LeadEnrichmentRecord(BaseModel):
    """Represents a single enriched attribute with provenance and verification status."""

    field_name: str
    enriched_value: str
    enrichment_source: str
    verification_status: Literal["verified", "inferred"]
    confidence_score: float = Field(ge=0.0, le=1.0)
    enriched_at: str | None = None


class LeadScoreResponse(BaseModel):
    """Transparent 100-point ICP score breakdown for a lead."""

    score_id: int | None = None
    lead_id: int
    industry_fit_score: int
    company_size_fit_score: int
    job_role_fit_score: int
    geographic_fit_score: int
    use_case_fit_score: int
    total_score: int
    qualification_category: Literal["High Fit", "Medium Fit", "Low Fit"]
    score_explanation: str
    component_details: dict[str, Any] = Field(default_factory=dict)
    scoring_version: str
    qualified_at: str


class LeadResponse(BaseModel):
    """Structured lead representation returned by the API."""

    lead_id: int
    external_lead_id: str | None = None
    company_id: int | None = None
    first_name: str
    last_name: str
    email: str
    raw_job_title: str | None = None
    job_title: str | None = None
    decision_maker_category: str | None = None
    raw_company_name: str | None = None
    company_name: str
    company_domain: str | None = None
    raw_industry: str | None = None
    industry: str | None = None
    industry_category: str | None = None
    employee_count: int | None = None
    company_size_band: str | None = None
    raw_country: str | None = None
    country: str | None = None
    lead_source: str
    use_case_notes: str
    status: LeadStatus
    completeness_score: float
    missing_fields: list[str] = Field(default_factory=list)
    current_score: int | None = None
    qualification_category: str | None = None
    score_explanation: str | None = None
    qualified_at: str | None = None
    is_synthetic: bool = True
    created_at: str
    updated_at: str


class LeadDetailResponse(LeadResponse):
    """Lead representation including enrichment provenance and latest score history."""

    enrichments: list[LeadEnrichmentRecord] = Field(default_factory=list)
    latest_score: LeadScoreResponse | None = None


class RejectedLeadResponse(BaseModel):
    """Rejected or duplicate lead audit record."""

    rejection_id: int
    import_batch_id: str | None = None
    external_lead_id: str | None = None
    raw_email: str | None = None
    raw_company_name: str | None = None
    rejection_reason: str
    missing_fields: list[str] = Field(default_factory=list)
    is_duplicate: bool
    rejected_at: str


class CSVImportSummary(BaseModel):
    """Summary metrics returned after importing a CSV lead list."""

    import_batch_id: str
    total_rows: int
    imported_count: int
    rejected_count: int
    duplicate_count: int
    invalid_or_incomplete_count: int
    auto_enriched_count: int = 0
    auto_scored_count: int = 0


ApprovalStatus = Literal["pending_review", "approved", "rejected"]


class OutreachGenerateRequest(BaseModel):
    """Request payload to generate an AI-personalized outreach draft for a lead."""

    lead_id: int
    auto_score_if_missing: bool = True


class OutreachApprovalRequest(BaseModel):
    """Human-in-the-loop approval decision before any email can be sent."""

    approval_status: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=2, max_length=100)
    notes: str | None = ""


class OutreachDraftEditRequest(BaseModel):
    """Payload for editing a draft subject line and email body before approval."""

    subject_line: str = Field(min_length=3, max_length=120)
    full_email_body: str = Field(min_length=10, max_length=4000)


class OutreachDraftResponse(BaseModel):
    """Stored AI outreach draft with prompt, 5 structured sections, and approval state."""

    draft_id: int
    lead_id: int
    model_used: str
    prompt_version: str
    prompt_text: str
    subject_line: str
    personalized_opening: str
    relevant_business_problem: str
    value_proposition: str
    call_to_action: str
    full_email_body: str
    validation_passed: bool
    validation_notes: list[str] = Field(default_factory=list)
    approval_status: ApprovalStatus
    approved_by: str | None = None
    approval_notes: str | None = None
    approved_at: str | None = None
    created_at: str


WorkflowStatus = Literal[
    "started",
    "succeeded",
    "skipped_duplicate",
    "validation_failed",
    "retrying",
    "failed",
]


class WorkflowLogCreateRequest(BaseModel):
    """Execution status log entry posted by n8n workflow nodes."""

    execution_id: str = Field(min_length=1, max_length=120)
    workflow_name: str = Field(default="GrowthPilot Lead Automation", max_length=120)
    lead_id: int | None = None
    raw_email: str | None = None
    step_name: str = Field(min_length=1, max_length=120)
    status: WorkflowStatus
    retry_count: int = Field(default=0, ge=0)
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkflowLogResponse(BaseModel):
    """Persisted workflow execution log record."""

    log_id: int
    execution_id: str
    workflow_name: str
    lead_id: int | None = None
    raw_email: str | None = None
    step_name: str
    status: WorkflowStatus
    retry_count: int
    error_message: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    logged_at: str


class LeadActivityResponse(BaseModel):
    """Lead activity history item for CRM timeline view."""

    activity_id: int
    lead_id: int
    activity_type: str
    activity_source: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    occurred_at: str


class CRMSyncLogResponse(BaseModel):
    """Audit record for Google Sheets or HubSpot CRM synchronization."""

    sync_id: int
    lead_id: int
    crm_provider: Literal["google_sheets", "hubspot"]
    crm_record_id: str | None = None
    sync_status: Literal["synced", "not_configured", "failed"]
    error_message: str | None = None
    synced_at: str
