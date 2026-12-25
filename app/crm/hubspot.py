"""Optional HubSpot CRM integration using HubSpot's official Contacts REST API v3."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

import httpx

from app.models import CRM_STAGE_LABELS

logger = logging.getLogger(__name__)

HUBSPOT_CONTACTS_URL = "https://api.hubapi.com/crm/v3/objects/contacts"


@dataclass
class HubSpotSyncResult:
    sync_status: str  # synced | not_configured | failed
    crm_record_id: str | None = None
    error_message: str | None = None
    properties: dict[str, Any] | None = None


class HubSpotCRMClient:
    """Optional HubSpot CRM v3 client (active only when HUBSPOT_ACCESS_TOKEN is set)."""

    def __init__(
        self,
        *,
        access_token: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.access_token = (
            access_token
            if access_token is not None
            else os.getenv("HUBSPOT_ACCESS_TOKEN", "").strip()
        )
        self.timeout = timeout

    @property
    def is_configured(self) -> bool:
        return bool(self.access_token)

    @staticmethod
    def build_contact_properties(lead: dict[str, Any]) -> dict[str, str]:
        stage_label = CRM_STAGE_LABELS.get(lead.get("status", "new"), str(lead.get("status", "new")))
        props: dict[str, str] = {
            "email": str(lead.get("email", "")),
            "firstname": str(lead.get("first_name", "")),
            "lastname": str(lead.get("last_name", "")),
            "company": str(lead.get("company_name", "")),
            "jobtitle": str(lead.get("job_title") or ""),
            "country": str(lead.get("country") or ""),
            "hs_lead_status": stage_label.upper().replace(" ", "_"),
        }
        return {k: v for k, v in props.items() if v}

    def sync_lead(self, lead: dict[str, Any]) -> HubSpotSyncResult:
        props = self.build_contact_properties(lead)
        if not self.is_configured:
            return HubSpotSyncResult(
                sync_status="not_configured",
                error_message="HubSpot integration is optional and not configured (set HUBSPOT_ACCESS_TOKEN).",
                properties=props,
            )

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        try:
            resp = httpx.post(
                HUBSPOT_CONTACTS_URL,
                headers=headers,
                json={"properties": props},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            hubspot_id = str(resp.json().get("id", ""))
            logger.info("Synced lead_id=%s to HubSpot contact_id=%s", lead.get("lead_id"), hubspot_id)
            return HubSpotSyncResult(
                sync_status="synced",
                crm_record_id=hubspot_id or None,
                properties=props,
            )
        except httpx.HTTPError as exc:
            logger.error("HubSpot sync failed for lead_id=%s: %s", lead.get("lead_id"), exc)
            return HubSpotSyncResult(
                sync_status="failed",
                error_message=str(exc),
                properties=props,
            )
