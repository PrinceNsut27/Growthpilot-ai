"""Transparent lead enrichment service separating verified facts from inferred classifications.

Note: This module intentionally performs ONLY deterministic, rule-based internal
enrichment and provenance tracking. It does NOT fabricate external API lookups.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from app.database import DatabaseManager
from app.models import LeadEnrichmentRecord

logger = logging.getLogger(__name__)

CORE_ICP_INDUSTRIES = {
    "SaaS",
    "IT Services",
    "Consulting",
    "Business Process Outsourcing",
    "Technology",
}
ADJACENT_INDUSTRIES = {"Financial Services", "Telecommunications", "Logistics"}
FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "outlook.com",
    "hotmail.com",
    "icloud.com",
    "protonmail.com",
}

KEY_PROFILE_FIELDS = [
    "job_title",
    "company_domain",
    "industry",
    "employee_count",
    "country",
    "use_case_notes",
]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def categorize_industry(industry: str | None) -> str:
    if not industry:
        return "Unknown"
    if industry in CORE_ICP_INDUSTRIES:
        return "Core ICP"
    if industry in ADJACENT_INDUSTRIES:
        return "Adjacent B2B"
    return "Non-ICP"


def group_company_size(employee_count: int | None) -> str:
    if employee_count is None:
        return "Unknown"
    if employee_count < 50:
        return "Micro (1-49)"
    if employee_count <= 250:
        return "Mid-Market Core (50-250)"
    if employee_count <= 1000:
        return "Mid-Market Upper (251-1000)"
    return "Enterprise (1000+)"


def classify_decision_maker(job_title: str | None) -> str:
    if not job_title:
        return "Unknown"
    lower = job_title.lower()
    if any(k in lower for k in ["coo", "chief operating", "head of sales", "vp of sales", "ceo", "founder"]):
        return "Executive Decision Maker"
    if any(k in lower for k in ["revenue operations", "revops", "sales operations", "sales ops"]):
        return "Operational Decision Maker"
    if any(k in lower for k in ["growth manager", "marketing director", "head of growth", "director of marketing"]):
        return "Growth & Marketing Leader"
    if any(k in lower for k in ["manager", "lead", "director", "head"]):
        return "Influencer / Manager"
    return "Individual Contributor / Non-ICP"


def infer_domain_from_email(email: str) -> str | None:
    if "@" not in email:
        return None
    domain = email.split("@", 1)[1].strip().lower()
    if not domain or domain in FREE_EMAIL_DOMAINS:
        return None
    return domain


class EnrichmentService:
    """Enriches validated leads with structured classifications and audit provenance."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def enrich_lead(self, lead_id: int) -> dict[str, Any]:
        """Enrich a single lead, separating verified inputs from inferred classifications."""
        now = utc_now_iso()
        with self.db.connection() as conn:
            lead = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            if not lead:
                raise LookupError(f"Lead {lead_id} not found")

            records: list[LeadEnrichmentRecord] = []

            # 1. Verified fields directly submitted by the lead / source
            if lead["industry"]:
                records.append(
                    LeadEnrichmentRecord(
                        field_name="industry",
                        enriched_value=lead["industry"],
                        enrichment_source="lead_submission",
                        verification_status="verified",
                        confidence_score=1.0,
                        enriched_at=now,
                    )
                )
            if lead["employee_count"] is not None:
                records.append(
                    LeadEnrichmentRecord(
                        field_name="employee_count",
                        enriched_value=str(lead["employee_count"]),
                        enrichment_source="lead_submission",
                        verification_status="verified",
                        confidence_score=1.0,
                        enriched_at=now,
                    )
                )
            if lead["job_title"]:
                records.append(
                    LeadEnrichmentRecord(
                        field_name="job_title",
                        enriched_value=lead["job_title"],
                        enrichment_source="lead_submission",
                        verification_status="verified",
                        confidence_score=1.0,
                        enriched_at=now,
                    )
                )
            if lead["country"]:
                records.append(
                    LeadEnrichmentRecord(
                        field_name="country",
                        enriched_value=lead["country"],
                        enrichment_source="lead_submission",
                        verification_status="verified",
                        confidence_score=1.0,
                        enriched_at=now,
                    )
                )

            # 2. Company domain: verified if provided, else inferred from corporate email
            company_domain = lead["company_domain"]
            if company_domain:
                records.append(
                    LeadEnrichmentRecord(
                        field_name="company_domain",
                        enriched_value=company_domain,
                        enrichment_source="lead_submission",
                        verification_status="verified",
                        confidence_score=1.0,
                        enriched_at=now,
                    )
                )
            else:
                inferred_domain = infer_domain_from_email(lead["email"])
                if inferred_domain:
                    company_domain = inferred_domain
                    records.append(
                        LeadEnrichmentRecord(
                            field_name="company_domain",
                            enriched_value=inferred_domain,
                            enrichment_source="email_domain_heuristic",
                            verification_status="inferred",
                            confidence_score=0.85,
                            enriched_at=now,
                        )
                    )

            # 3. Rule-based inferred classifications (explicitly marked 'inferred')
            industry_category = categorize_industry(lead["industry"])
            records.append(
                LeadEnrichmentRecord(
                    field_name="industry_category",
                    enriched_value=industry_category,
                    enrichment_source="icp_taxonomy_rules",
                    verification_status="inferred",
                    confidence_score=0.95 if industry_category != "Unknown" else 0.0,
                    enriched_at=now,
                )
            )

            company_size_band = group_company_size(lead["employee_count"])
            records.append(
                LeadEnrichmentRecord(
                    field_name="company_size_band",
                    enriched_value=company_size_band,
                    enrichment_source="company_size_bucketing_rules",
                    verification_status="inferred",
                    confidence_score=0.95 if company_size_band != "Unknown" else 0.0,
                    enriched_at=now,
                )
            )

            decision_maker_category = classify_decision_maker(lead["job_title"])
            records.append(
                LeadEnrichmentRecord(
                    field_name="decision_maker_category",
                    enriched_value=decision_maker_category,
                    enrichment_source="role_authority_rules",
                    verification_status="inferred",
                    confidence_score=0.90 if decision_maker_category != "Unknown" else 0.0,
                    enriched_at=now,
                )
            )

            # 4. Identify missing profile information
            effective_values = {
                "job_title": lead["job_title"],
                "company_domain": company_domain,
                "industry": lead["industry"],
                "employee_count": lead["employee_count"],
                "country": lead["country"],
                "use_case_notes": lead["use_case_notes"],
            }
            missing_fields = [
                field for field in KEY_PROFILE_FIELDS if not effective_values.get(field)
            ]
            completeness_score = round(
                ((len(KEY_PROFILE_FIELDS) - len(missing_fields)) / len(KEY_PROFILE_FIELDS)) * 100.0,
                1,
            )

            # Persist enrichment records cleanly (replace prior snapshot for idempotency)
            conn.execute("DELETE FROM lead_enrichments WHERE lead_id = ?", (lead_id,))
            for rec in records:
                conn.execute(
                    """
                    INSERT INTO lead_enrichments (
                        lead_id, field_name, enriched_value, enrichment_source,
                        verification_status, confidence_score, enriched_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        lead_id,
                        rec.field_name,
                        rec.enriched_value,
                        rec.enrichment_source,
                        rec.verification_status,
                        rec.confidence_score,
                        rec.enriched_at,
                    ),
                )

            # Record missing field flags
            conn.execute(
                "DELETE FROM data_quality_flags WHERE lead_id = ? AND issue_type = 'missing_enrichment_field'",
                (lead_id,),
            )
            for field in missing_fields:
                severity = "high" if field in {"industry", "job_title", "employee_count"} else "low"
                conn.execute(
                    """
                    INSERT INTO data_quality_flags (lead_id, issue_type, field_name, severity, details, detected_at)
                    VALUES (?, 'missing_enrichment_field', ?, ?, ?, ?)
                    """,
                    (
                        lead_id,
                        field,
                        severity,
                        f"Field '{field}' is missing and could not be verified from submission.",
                        now,
                    ),
                )

            next_status = "enriched" if lead["status"] == "new" else lead["status"]
            conn.execute(
                """
                UPDATE leads
                SET company_domain = ?,
                    industry_category = ?,
                    company_size_band = ?,
                    decision_maker_category = ?,
                    completeness_score = ?,
                    missing_fields_json = ?,
                    status = ?,
                    updated_at = ?
                WHERE lead_id = ?
                """,
                (
                    company_domain,
                    industry_category,
                    company_size_band,
                    decision_maker_category,
                    completeness_score,
                    json.dumps(missing_fields),
                    next_status,
                    now,
                    lead_id,
                ),
            )

            if lead["company_id"] is not None:
                conn.execute(
                    """
                    UPDATE companies
                    SET domain = COALESCE(domain, ?),
                        industry_category = ?,
                        company_size_band = ?,
                        updated_at = ?
                    WHERE company_id = ?
                    """,
                    (company_domain, industry_category, company_size_band, now, lead["company_id"]),
                )

        logger.info(
            "Enriched lead_id=%s: industry=%s size=%s role=%s completeness=%.1f%%",
            lead_id,
            industry_category,
            company_size_band,
            decision_maker_category,
            completeness_score,
        )
        return {
            "lead_id": lead_id,
            "industry_category": industry_category,
            "company_size_band": company_size_band,
            "decision_maker_category": decision_maker_category,
            "company_domain": company_domain,
            "completeness_score": completeness_score,
            "missing_fields": missing_fields,
            "enrichments": [r.model_dump() for r in records],
        }

    def enrich_all(self, lead_ids: list[int] | None = None) -> int:
        if lead_ids is None:
            with self.db.connection() as conn:
                rows = conn.execute("SELECT lead_id FROM leads ORDER BY lead_id ASC").fetchall()
                lead_ids = [int(r["lead_id"]) for r in rows]
        for lid in lead_ids:
            self.enrich_lead(lid)
        return len(lead_ids)
