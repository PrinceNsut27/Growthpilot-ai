"""Google Sheets CRM integration (official Google Sheets REST API v4)."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from app.models import CRM_STAGE_LABELS

logger = logging.getLogger(__name__)

GOOGLE_SHEETS_API_BASE = "https://sheets.googleapis.com/v4/spreadsheets"

SHEET_COLUMNS = [
    "lead_id",
    "full_name",
    "email",
    "company_name",
    "job_title",
    "industry",
    "country",
    "lead_source",
    "crm_stage",
    "icp_score",
    "qualification_category",
    "draft_subject",
    "draft_approval_status",
    "is_synthetic",
]


@dataclass
class GoogleSheetsSyncResult:
    sync_status: str  # synced | not_configured | failed
    crm_record_id: str | None = None
    error_message: str | None = None
    row_values: list[Any] | None = None


class GoogleSheetsCRMClient:
    """Appends lead + outreach draft records to Google Sheets via API v4."""

    def __init__(
        self,
        *,
        spreadsheet_id: str | None = None,
        sheet_name: str | None = None,
        access_token: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.spreadsheet_id = (
            spreadsheet_id
            if spreadsheet_id is not None
            else os.getenv("GOOGLE_SHEETS_SPREADSHEET_ID", "").strip()
        )
        self.sheet_name = (
            sheet_name
            if sheet_name is not None
            else os.getenv("GOOGLE_SHEETS_SHEET_NAME", "Qualified_Leads_and_Drafts").strip()
        )
        self.access_token = (
            access_token
            if access_token is not None
            else os.getenv("GOOGLE_SHEETS_ACCESS_TOKEN", "").strip()
        )
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.spreadsheet_id and self.access_token)

    @staticmethod
    def format_row(lead: dict[str, Any], latest_draft: dict[str, Any] | None = None) -> list[Any]:
        full_name = f"{lead.get('first_name', '')} {lead.get('last_name', '')}".strip()
        stage_label = CRM_STAGE_LABELS.get(lead.get("status", "new"), str(lead.get("status", "new")))
        return [
            lead.get("lead_id"),
            full_name,
            lead.get("email", ""),
            lead.get("company_name", ""),
            lead.get("job_title") or "",
            lead.get("industry") or "",
            lead.get("country") or "",
            lead.get("lead_source") or "",
            stage_label,
            lead.get("current_score") if lead.get("current_score") is not None else "",
            lead.get("qualification_category") or "",
            latest_draft.get("subject_line", "") if latest_draft else "",
            latest_draft.get("approval_status", "") if latest_draft else "",
            "true" if lead.get("is_synthetic", True) else "false",
        ]

    def sync_lead(
        self,
        lead: dict[str, Any],
        latest_draft: dict[str, Any] | None = None,
    ) -> GoogleSheetsSyncResult:
        row = self.format_row(lead, latest_draft)
        if not self.is_configured:
            return GoogleSheetsSyncResult(
                sync_status="not_configured",
                error_message=(
                    "Google Sheets credentials not configured "
                    "(set GOOGLE_SHEETS_SPREADSHEET_ID and GOOGLE_SHEETS_ACCESS_TOKEN)."
                ),
                row_values=row,
            )

        url = (
            f"{GOOGLE_SHEETS_API_BASE}/{self.spreadsheet_id}/values/"
            f"{self.sheet_name}!A:N:append"
        )
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        try:
            resp = httpx.post(
                url,
                params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
                headers=headers,
                json={"values": [row]},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            updated_range = resp.json().get("updates", {}).get("updatedRange")
            logger.info("Synced lead_id=%s to Google Sheets (%s)", lead.get("lead_id"), updated_range)
            return GoogleSheetsSyncResult(
                sync_status="synced",
                crm_record_id=updated_range,
                row_values=row,
            )
        except httpx.HTTPError as exc:
            logger.error("Google Sheets sync failed for lead_id=%s: %s", lead.get("lead_id"), exc)
            return GoogleSheetsSyncResult(
                sync_status="failed",
                error_message=str(exc),
                row_values=row,
            )
