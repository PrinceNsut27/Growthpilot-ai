"""Unified CRM service managing lead activities and Google Sheets / optional HubSpot sync."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.crm.google_sheets import GoogleSheetsCRMClient
from app.crm.hubspot import HubSpotCRMClient
from app.database import DatabaseManager
from app.models import CRMSyncLogResponse, LeadActivityResponse


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class CRMService:
    """Coordinates CRM synchronization, audit logging, and lead activity history."""

    def __init__(
        self,
        db: DatabaseManager,
        *,
        sheets_client: GoogleSheetsCRMClient | None = None,
        hubspot_client: HubSpotCRMClient | None = None,
    ) -> None:
        self.db = db
        self.sheets_client = sheets_client or GoogleSheetsCRMClient()
        self.hubspot_client = hubspot_client or HubSpotCRMClient()

    def _fetch_lead_and_draft(self, lead_id: int) -> tuple[dict[str, Any], dict[str, Any] | None]:
        with self.db.connection() as conn:
            lead = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            if not lead:
                raise LookupError(f"Lead {lead_id} not found")
            draft = conn.execute(
                "SELECT * FROM ai_personalizations WHERE lead_id = ? ORDER BY draft_id DESC LIMIT 1",
                (lead_id,),
            ).fetchone()
        return dict(lead), (dict(draft) if draft else None)

    def _record_sync(
        self,
        *,
        lead_id: int,
        provider: str,
        sync_status: str,
        crm_record_id: str | None,
        payload: Any,
        error_message: str | None,
    ) -> CRMSyncLogResponse:
        now = utc_now_iso()
        with self.db.connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO crm_sync_logs (
                    lead_id, crm_provider, crm_record_id, sync_status,
                    payload_json, error_message, synced_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lead_id,
                    provider,
                    crm_record_id,
                    sync_status,
                    json.dumps(payload, default=str),
                    error_message,
                    now,
                ),
            )
            sync_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO lead_activities (lead_id, activity_type, activity_source, metadata_json, occurred_at)
                VALUES (?, 'crm_sync', ?, ?, ?)
                """,
                (
                    lead_id,
                    provider,
                    json.dumps(
                        {
                            "sync_status": sync_status,
                            "crm_record_id": crm_record_id,
                            "error": error_message,
                        }
                    ),
                    now,
                ),
            )
        return CRMSyncLogResponse(
            sync_id=sync_id,
            lead_id=lead_id,
            crm_provider=provider,  # type: ignore[arg-type]
            crm_record_id=crm_record_id,
            sync_status=sync_status,  # type: ignore[arg-type]
            error_message=error_message,
            synced_at=now,
        )

    def sync_to_google_sheets(self, lead_id: int) -> CRMSyncLogResponse:
        lead, draft = self._fetch_lead_and_draft(lead_id)
        result = self.sheets_client.sync_lead(lead, draft)
        return self._record_sync(
            lead_id=lead_id,
            provider="google_sheets",
            sync_status=result.sync_status,
            crm_record_id=result.crm_record_id,
            payload={"row": result.row_values},
            error_message=result.error_message,
        )

    def sync_to_hubspot(self, lead_id: int) -> CRMSyncLogResponse:
        lead, _ = self._fetch_lead_and_draft(lead_id)
        result = self.hubspot_client.sync_lead(lead)
        return self._record_sync(
            lead_id=lead_id,
            provider="hubspot",
            sync_status=result.sync_status,
            crm_record_id=result.crm_record_id,
            payload={"properties": result.properties},
            error_message=result.error_message,
        )

    def get_lead_activities(self, lead_id: int) -> list[LeadActivityResponse]:
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM lead_activities
                WHERE lead_id = ?
                ORDER BY occurred_at DESC, activity_id DESC
                """,
                (lead_id,),
            ).fetchall()
        return [
            LeadActivityResponse(
                activity_id=r["activity_id"],
                lead_id=r["lead_id"],
                activity_type=r["activity_type"],
                activity_source=r["activity_source"],
                metadata=json.loads(r["metadata_json"] or "{}"),
                occurred_at=r["occurred_at"],
            )
            for r in rows
        ]

    def list_sync_logs(
        self,
        *,
        lead_id: int | None = None,
        provider: str | None = None,
        limit: int = 100,
    ) -> list[CRMSyncLogResponse]:
        clauses: list[str] = []
        params: list[Any] = []
        if lead_id is not None:
            clauses.append("lead_id = ?")
            params.append(lead_id)
        if provider:
            clauses.append("crm_provider = ?")
            params.append(provider)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM crm_sync_logs {where_sql} ORDER BY sync_id DESC LIMIT ?"
        params.append(limit)
        with self.db.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            CRMSyncLogResponse(
                sync_id=r["sync_id"],
                lead_id=r["lead_id"],
                crm_provider=r["crm_provider"],
                crm_record_id=r["crm_record_id"],
                sync_status=r["sync_status"],
                error_message=r["error_message"],
                synced_at=r["synced_at"],
            )
            for r in rows
        ]
