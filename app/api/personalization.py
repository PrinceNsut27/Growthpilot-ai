"""FastAPI endpoints for AI outreach personalization and human approval."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.database import DatabaseManager
from app.models import (
    OutreachApprovalRequest,
    OutreachDraftEditRequest,
    OutreachDraftResponse,
    OutreachGenerateRequest,
)
from app.personalization.openai_client import (
    LLMClientProtocol,
    OpenAIConfigError,
    OpenAIGenerationError,
)
from app.personalization.service import DraftValidationFailedError, PersonalizationService

router = APIRouter(prefix="/api/v1/personalization", tags=["AI Personalization"])


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


def get_llm_client(request: Request) -> LLMClientProtocol | None:
    return getattr(request.app.state, "llm_client", None)


@router.post(
    "/generate",
    response_model=OutreachDraftResponse,
    status_code=status.HTTP_201_CREATED,
)
def generate_outreach_draft(
    payload: OutreachGenerateRequest,
    db: DatabaseManager = Depends(get_db),
    llm_client: LLMClientProtocol | None = Depends(get_llm_client),
) -> OutreachDraftResponse:
    """Generate and validate a personalized outreach email draft (saved as pending_review)."""
    service = PersonalizationService(db, llm_client=llm_client)
    try:
        return service.generate_draft(
            payload.lead_id,
            auto_score_if_missing=payload.auto_score_if_missing,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OpenAIConfigError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DraftValidationFailedError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": str(exc), "violations": exc.violations},
        ) from exc
    except OpenAIGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/drafts", response_model=list[OutreachDraftResponse])
def list_outreach_drafts(
    lead_id: int | None = None,
    approval_status: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: DatabaseManager = Depends(get_db),
) -> list[OutreachDraftResponse]:
    """List generated outreach drafts filtered by lead or human approval status."""
    return PersonalizationService(db).list_drafts(
        lead_id=lead_id,
        approval_status=approval_status,
        limit=limit,
    )


@router.get("/drafts/{draft_id}", response_model=OutreachDraftResponse)
def get_outreach_draft(
    draft_id: int,
    db: DatabaseManager = Depends(get_db),
) -> OutreachDraftResponse:
    draft = PersonalizationService(db).get_draft(draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail=f"Draft {draft_id} not found.")
    return draft


@router.patch("/drafts/{draft_id}", response_model=OutreachDraftResponse)
def edit_outreach_draft(
    draft_id: int,
    payload: OutreachDraftEditRequest,
    db: DatabaseManager = Depends(get_db),
) -> OutreachDraftResponse:
    """Edit a generated email draft's subject line and body prior to approval."""
    updated = PersonalizationService(db).edit_draft_content(
        draft_id,
        subject_line=payload.subject_line,
        full_email_body=payload.full_email_body,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Draft {draft_id} not found.")
    return updated


@router.patch("/drafts/{draft_id}/approval", response_model=OutreachDraftResponse)
def review_outreach_draft(
    draft_id: int,
    payload: OutreachApprovalRequest,
    db: DatabaseManager = Depends(get_db),
) -> OutreachDraftResponse:
    """Human approval gate required before any outreach draft can be sent."""
    updated = PersonalizationService(db).review_draft(
        draft_id,
        approval_status=payload.approval_status,
        reviewer=payload.reviewer,
        notes=payload.notes,
    )
    if not updated:
        raise HTTPException(status_code=404, detail=f"Draft {draft_id} not found.")
    return updated
