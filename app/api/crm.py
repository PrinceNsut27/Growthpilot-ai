"""FastAPI endpoints for CRM synchronization (Google Sheets + optional HubSpot) and activity history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.crm.service import CRMService
from app.database import DatabaseManager
from app.models import CRMSyncLogResponse, LeadActivityResponse

router = APIRouter(prefix="/api/v1/crm", tags=["CRM Integration"])


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


@router.post("/leads/{lead_id}/sync/google-sheets", response_model=CRMSyncLogResponse)
def sync_lead_google_sheets(lead_id: int, db: DatabaseManager = Depends(get_db)) -> CRMSyncLogResponse:
    try:
        return CRMService(db).sync_to_google_sheets(lead_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/leads/{lead_id}/sync/hubspot", response_model=CRMSyncLogResponse)
def sync_lead_hubspot(lead_id: int, db: DatabaseManager = Depends(get_db)) -> CRMSyncLogResponse:
    try:
        return CRMService(db).sync_to_hubspot(lead_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/leads/{lead_id}/activities", response_model=list[LeadActivityResponse])
def get_lead_activities(lead_id: int, db: DatabaseManager = Depends(get_db)) -> list[LeadActivityResponse]:
    return CRMService(db).get_lead_activities(lead_id)


@router.get("/sync-logs", response_model=list[CRMSyncLogResponse])
def list_sync_logs(
    lead_id: int | None = None,
    provider: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: DatabaseManager = Depends(get_db),
) -> list[CRMSyncLogResponse]:
    return CRMService(db).list_sync_logs(lead_id=lead_id, provider=provider, limit=limit)
