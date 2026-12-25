"""FastAPI endpoints for n8n workflow execution logging and audit trails."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status

from app.database import DatabaseManager
from app.models import WorkflowLogCreateRequest, WorkflowLogResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/workflows", tags=["Workflow Logs"])


def get_db(request: Request) -> DatabaseManager:
    return request.app.state.db


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@router.post("/logs", response_model=WorkflowLogResponse, status_code=status.HTTP_201_CREATED)
def record_workflow_log(
    payload: WorkflowLogCreateRequest,
    db: DatabaseManager = Depends(get_db),
) -> WorkflowLogResponse:
    """Persist an n8n workflow execution status or failure record."""
    now = utc_now_iso()
    with db.connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO workflow_execution_logs (
                execution_id, workflow_name, lead_id, raw_email, step_name,
                status, retry_count, error_message, metadata_json, logged_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.execution_id,
                payload.workflow_name,
                payload.lead_id,
                payload.raw_email,
                payload.step_name,
                payload.status,
                payload.retry_count,
                payload.error_message,
                json.dumps(payload.metadata, default=str),
                now,
            ),
        )
        log_id = int(cur.lastrowid)

    logger.info(
        "Workflow log [%s] step=%s status=%s lead_id=%s",
        payload.execution_id,
        payload.step_name,
        payload.status,
        payload.lead_id,
    )
    return WorkflowLogResponse(
        log_id=log_id,
        execution_id=payload.execution_id,
        workflow_name=payload.workflow_name,
        lead_id=payload.lead_id,
        raw_email=payload.raw_email,
        step_name=payload.step_name,
        status=payload.status,
        retry_count=payload.retry_count,
        error_message=payload.error_message,
        metadata=payload.metadata,
        logged_at=now,
    )


@router.get("/logs", response_model=list[WorkflowLogResponse])
def list_workflow_logs(
    execution_id: str | None = None,
    log_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: DatabaseManager = Depends(get_db),
) -> list[WorkflowLogResponse]:
    """Retrieve workflow execution logs for reliability monitoring."""
    clauses: list[str] = []
    params: list[Any] = []
    if execution_id:
        clauses.append("execution_id = ?")
        params.append(execution_id)
    if log_status:
        clauses.append("status = ?")
        params.append(log_status)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"SELECT * FROM workflow_execution_logs {where_sql} ORDER BY log_id DESC LIMIT ?"
    params.append(limit)
    with db.connection() as conn:
        rows = conn.execute(query, params).fetchall()

    return [
        WorkflowLogResponse(
            log_id=r["log_id"],
            execution_id=r["execution_id"],
            workflow_name=r["workflow_name"],
            lead_id=r["lead_id"],
            raw_email=r["raw_email"],
            step_name=r["step_name"],
            status=r["status"],
            retry_count=r["retry_count"],
            error_message=r["error_message"],
            metadata=json.loads(r["metadata_json"] or "{}"),
            logged_at=r["logged_at"],
        )
        for r in rows
    ]
