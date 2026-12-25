"""FastAPI endpoints for lead capture, import, retrieval, enrichment, scoring, and status updates."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.database import DatabaseManager
from app.models import (
    CSVImportSummary,
    LeadCreateRequest,
    LeadDetailResponse,
    LeadResponse,
    LeadScoreResponse,
    LeadStatusUpdateRequest,
    RejectedLeadResponse,
)
from app.scoring.icp_scoring import ICPScoringEngine
from app.services.enrichment_service import EnrichmentService
from app.services.lead_service import LeadService, LeadValidationError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/leads", tags=["Leads"])


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
def create_lead(
    payload: LeadCreateRequest,
    auto_enrich: bool = Query(default=False, description="Automatically enrich after creation"),
    auto_score: bool = Query(default=False, description="Automatically score after creation"),
    db: DatabaseManager = Depends(get_db),
) -> LeadResponse:
    """Create a new lead after validation, standardization, and duplicate checks."""
    service = LeadService(db)
    try:
        lead = service.create_lead(payload)
    except LeadValidationError as exc:
        code = status.HTTP_409_CONFLICT if exc.is_duplicate else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(
            status_code=code,
            detail={
                "message": str(exc),
                "is_duplicate": exc.is_duplicate,
                "missing_fields": exc.missing_fields,
                "rejection_id": exc.rejection_id,
            },
        ) from exc

    if auto_enrich or auto_score:
        EnrichmentService(db).enrich_lead(lead.lead_id)
    if auto_score:
        ICPScoringEngine(db).score_lead(lead.lead_id, auto_enrich=False)

    refreshed = service.get_lead(lead.lead_id)
    assert refreshed is not None
    return refreshed


@router.post("/import", response_model=CSVImportSummary, status_code=status.HTTP_200_OK)
async def import_leads_csv(
    request: Request,
    auto_enrich: bool = Query(default=True, description="Automatically enrich imported leads"),
    auto_score: bool = Query(default=True, description="Automatically score imported leads"),
    db: DatabaseManager = Depends(get_db),
) -> CSVImportSummary:
    """Import a CSV lead list via raw ``text/csv`` body or JSON ``{"csv_content": "..."}``."""
    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Request body is empty; provide CSV content.")

    content_type = request.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            body_json = json.loads(raw_bytes.decode("utf-8"))
            csv_content = body_json.get("csv_content", "")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid JSON payload: {exc}") from exc
    else:
        csv_content = raw_bytes.decode("utf-8", errors="replace")

    if not csv_content.strip():
        raise HTTPException(status_code=400, detail="CSV content cannot be empty.")

    service = LeadService(db)
    try:
        summary, imported_ids = service.import_csv_content(csv_content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if auto_enrich and imported_ids:
        summary.auto_enriched_count = EnrichmentService(db).enrich_all(imported_ids)
    if auto_score and imported_ids:
        ICPScoringEngine(db).score_all(imported_ids)
        summary.auto_scored_count = len(imported_ids)

    return summary


@router.get("/rejected", response_model=list[RejectedLeadResponse])
def list_rejected_leads(
    import_batch_id: str | None = None,
    duplicates_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: DatabaseManager = Depends(get_db),
) -> list[RejectedLeadResponse]:
    """Retrieve rejected, incomplete, and duplicate leads for data quality auditing."""
    return LeadService(db).list_rejected_leads(
        import_batch_id=import_batch_id,
        duplicates_only=duplicates_only,
        limit=limit,
        offset=offset,
    )


@router.get("", response_model=list[LeadResponse])
def list_leads(
    email: str | None = None,
    lead_status: str | None = Query(default=None, alias="status"),
    qualification_category: str | None = None,
    industry: str | None = None,
    min_score: int | None = Query(default=None, ge=0, le=100),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: DatabaseManager = Depends(get_db),
) -> list[LeadResponse]:
    """Retrieve validated leads with optional filtering and pagination."""
    return LeadService(db).list_leads(
        email=email,
        status=lead_status,
        qualification_category=qualification_category,
        industry=industry,
        min_score=min_score,
        limit=limit,
        offset=offset,
    )


@router.get("/{lead_id}", response_model=LeadDetailResponse)
def get_lead_detail(lead_id: int, db: DatabaseManager = Depends(get_db)) -> LeadDetailResponse:
    """Retrieve a single lead along with enrichment provenance and latest ICP score."""
    detail = LeadService(db).get_lead_detail(lead_id)
    if not detail:
        raise HTTPException(status_code=404, detail=f"Lead {lead_id} not found.")
    return detail


@router.post("/{lead_id}/enrich")
def enrich_lead(lead_id: int, db: DatabaseManager = Depends(get_db)) -> dict[str, Any]:
    """Run transparent rule-based enrichment on a specific lead."""
    try:
        return EnrichmentService(db).enrich_lead(lead_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/enrich-all")
def enrich_all_leads(db: DatabaseManager = Depends(get_db)) -> dict[str, int]:
    """Enrich all stored leads in batch."""
    count = EnrichmentService(db).enrich_all()
    return {"enriched_count": count}


@router.post("/{lead_id}/score", response_model=LeadScoreResponse)
def score_lead(lead_id: int, db: DatabaseManager = Depends(get_db)) -> LeadScoreResponse:
    """Calculate and persist the 100-point ICP score for a specific lead."""
    try:
        return ICPScoringEngine(db).score_lead(lead_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/score-all")
def score_all_leads(db: DatabaseManager = Depends(get_db)) -> dict[str, Any]:
    """Score all stored leads and return qualification tier counts."""
    counts = ICPScoringEngine(db).score_all()
    return {"total_scored": sum(counts.values()), "distribution": counts}


@router.patch("/{lead_id}/status", response_model=LeadResponse)
def update_lead_status(
    lead_id: int,
    payload: LeadStatusUpdateRequest,
    db: DatabaseManager = Depends(get_db),
) -> LeadResponse:
    """Update a lead's operational lifecycle status."""
    updated = LeadService(db).update_lead_status(lead_id, payload.status, payload.note)
    if not updated:
        raise HTTPException(status_code=404, detail=f"Lead {lead_id} not found.")
    return updated
