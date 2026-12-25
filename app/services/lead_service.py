"""Lead capture, validation, standardization, deduplication, and persistence service."""

from __future__ import annotations

import csv
import io
import json
import logging
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.database import DatabaseManager
from app.models import (
    CSVImportSummary,
    LeadCreateRequest,
    LeadDetailResponse,
    LeadEnrichmentRecord,
    LeadResponse,
    LeadScoreResponse,
    LeadStatus,
    RejectedLeadResponse,
)

logger = logging.getLogger(__name__)

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")

INDUSTRY_STANDARDIZATION_MAP: dict[str, str] = {
    "saas": "SaaS",
    "software as a service": "SaaS",
    "b2b saas": "SaaS",
    "it services": "IT Services",
    "it consulting & services": "IT Services",
    "information technology services": "IT Services",
    "information technology": "IT Services",
    "consulting": "Consulting",
    "management consulting": "Consulting",
    "advisory": "Consulting",
    "business process outsourcing": "Business Process Outsourcing",
    "bpo": "Business Process Outsourcing",
    "outsourcing": "Business Process Outsourcing",
    "technology": "Technology",
    "tech": "Technology",
    "technology & software": "Technology",
    "financial services": "Financial Services",
    "fintech": "Financial Services",
    "retail": "Retail",
    "hospitality": "Hospitality",
}

JOB_TITLE_STANDARDIZATION_MAP: dict[str, str] = {
    "head of sales": "Head of Sales",
    "vp of sales": "Head of Sales",
    "vp sales": "Head of Sales",
    "sales operations manager": "Sales Operations Manager",
    "sales ops manager": "Sales Operations Manager",
    "sales ops lead": "Sales Operations Manager",
    "growth manager": "Growth Manager",
    "head of growth": "Growth Manager",
    "marketing director": "Marketing Director",
    "director of marketing": "Marketing Director",
    "coo": "COO",
    "chief operating officer": "COO",
    "revenue operations manager": "Revenue Operations Manager",
    "revops manager": "Revenue Operations Manager",
    "rev ops manager": "Revenue Operations Manager",
    "account executive": "Account Executive",
    "customer support specialist": "Customer Support Specialist",
    "marketing intern": "Marketing Intern",
    "operations analyst": "Operations Analyst",
}

COUNTRY_STANDARDIZATION_MAP: dict[str, str] = {
    "usa": "United States",
    "u.s.": "United States",
    "u.s.a.": "United States",
    "us": "United States",
    "united states": "United States",
    "united states of america": "United States",
    "uk": "United Kingdom",
    "u.k.": "United Kingdom",
    "britain": "United Kingdom",
    "great britain": "United Kingdom",
    "united kingdom": "United Kingdom",
    "ca": "Canada",
    "canada": "Canada",
    "de": "Germany",
    "germany": "Germany",
    "in": "India",
    "india": "India",
    "au": "Australia",
    "australia": "Australia",
    "sg": "Singapore",
    "singapore": "Singapore",
    "nl": "Netherlands",
    "netherlands": "Netherlands",
}

COMPANY_SUFFIX_TOKENS = {"inc.", "inc", "llc", "ltd.", "ltd", "corp.", "corp", "co.", "pvt."}


class LeadValidationError(ValueError):
    """Raised when a single lead submission fails validation or is a duplicate."""

    def __init__(
        self,
        message: str,
        *,
        missing_fields: list[str] | None = None,
        is_duplicate: bool = False,
        rejection_id: int | None = None,
    ) -> None:
        super().__init__(message)
        self.missing_fields = missing_fields or []
        self.is_duplicate = is_duplicate
        self.rejection_id = rejection_id


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", str(value).strip())


def standardize_email(raw_email: Any) -> str:
    return clean_text(raw_email).lower()


def is_valid_email(email: str) -> bool:
    return bool(email and EMAIL_REGEX.match(email))


def standardize_company_name(raw_name: Any) -> str:
    cleaned = clean_text(raw_name)
    if not cleaned:
        return ""
    words = cleaned.split(" ")
    normalized_words: list[str] = []
    for word in words:
        lower = word.lower()
        if lower in {"inc.", "inc"}:
            normalized_words.append("Inc.")
        elif lower in {"llc"}:
            normalized_words.append("LLC")
        elif lower in {"ltd.", "ltd"}:
            normalized_words.append("Ltd.")
        elif lower in {"corp.", "corp"}:
            normalized_words.append("Corp.")
        elif word.isupper() and len(word) <= 4:
            normalized_words.append(word)
        else:
            normalized_words.append(word.capitalize())
    return " ".join(normalized_words)


def normalize_company_key(company_name: str) -> str:
    tokens = [
        t
        for t in re.sub(r"[^a-z0-9\s]", "", company_name.lower()).split()
        if t not in COMPANY_SUFFIX_TOKENS
    ]
    return " ".join(tokens)


def standardize_industry(raw_industry: Any) -> str | None:
    cleaned = clean_text(raw_industry)
    if not cleaned:
        return None
    mapped = INDUSTRY_STANDARDIZATION_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned.title()


def standardize_job_title(raw_title: Any) -> str | None:
    cleaned = clean_text(raw_title)
    if not cleaned:
        return None
    mapped = JOB_TITLE_STANDARDIZATION_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned.title()


def standardize_country(raw_country: Any) -> str | None:
    cleaned = clean_text(raw_country)
    if not cleaned:
        return None
    mapped = COUNTRY_STANDARDIZATION_MAP.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned.title()


def parse_employee_count(raw_value: Any) -> tuple[int | None, str | None]:
    """Parse employee count safely, returning (value, warning_message)."""
    cleaned = clean_text(raw_value)
    if not cleaned:
        return None, None
    try:
        parsed = int(cleaned)
    except ValueError:
        return None, f"Invalid non-integer employee_count value: '{cleaned}'"
    if parsed <= 0:
        return None, f"Invalid non-positive employee_count value: '{cleaned}'"
    return parsed, None


def parse_bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y"}:
        return True
    if text in {"0", "false", "no", "n"}:
        return False
    return default


class LeadService:
    """Manages lead validation, standardization, deduplication, storage, and retrieval."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def validate_raw_payload(self, payload: dict[str, Any]) -> tuple[bool, list[str], list[str]]:
        """Validate mandatory fields and email format.

        Returns ``(is_valid, missing_fields, error_reasons)``.
        """
        missing: list[str] = []
        errors: list[str] = []

        first_name = clean_text(payload.get("first_name"))
        email = standardize_email(payload.get("email"))
        company_name = clean_text(payload.get("company_name"))

        if not first_name:
            missing.append("first_name")
        if not email:
            missing.append("email")
        if not company_name:
            missing.append("company_name")

        if missing:
            errors.append(f"Missing mandatory fields: {', '.join(missing)}")

        if email and not is_valid_email(email):
            errors.append(f"Invalid email format: '{email}'")

        return len(errors) == 0, missing, errors

    def _log_rejected_lead(
        self,
        conn: sqlite3.Connection,
        payload: dict[str, Any],
        reason: str,
        *,
        missing_fields: list[str] | None = None,
        is_duplicate: bool = False,
        import_batch_id: str | None = None,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO rejected_leads (
                import_batch_id, external_lead_id, raw_email, raw_company_name,
                raw_payload_json, rejection_reason, missing_fields_json, is_duplicate, rejected_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                import_batch_id,
                clean_text(payload.get("external_lead_id")) or None,
                clean_text(payload.get("email")) or None,
                clean_text(payload.get("company_name")) or None,
                json.dumps(payload, default=str),
                reason,
                json.dumps(missing_fields or []),
                1 if is_duplicate else 0,
                utc_now_iso(),
            ),
        )
        return int(cur.lastrowid)

    def _upsert_company(
        self,
        conn: sqlite3.Connection,
        *,
        company_name: str,
        domain: str | None,
        industry: str | None,
        employee_count: int | None,
        country: str | None,
        is_synthetic: bool,
    ) -> int:
        norm_key = normalize_company_key(company_name) or company_name.lower()
        existing = conn.execute(
            "SELECT company_id, domain, industry, employee_count, country FROM companies WHERE normalized_name = ?",
            (norm_key,),
        ).fetchone()
        now = utc_now_iso()
        if existing:
            conn.execute(
                """
                UPDATE companies
                SET domain = COALESCE(domain, ?),
                    industry = COALESCE(industry, ?),
                    employee_count = COALESCE(employee_count, ?),
                    country = COALESCE(country, ?),
                    updated_at = ?
                WHERE company_id = ?
                """,
                (domain, industry, employee_count, country, now, existing["company_id"]),
            )
            return int(existing["company_id"])

        cur = conn.execute(
            """
            INSERT INTO companies (
                company_name, normalized_name, domain, industry,
                employee_count, country, is_synthetic, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                company_name,
                norm_key,
                domain,
                industry,
                employee_count,
                country,
                1 if is_synthetic else 0,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    def _ingest_single_record(
        self,
        conn: sqlite3.Connection,
        payload: dict[str, Any],
        *,
        import_batch_id: str | None = None,
    ) -> tuple[int | None, int | None, str | None, bool]:
        """Insert a single lead or log it as rejected.

        Returns ``(lead_id, rejection_id, error_reason, is_duplicate)``.
        """
        is_valid, missing_fields, errors = self.validate_raw_payload(payload)
        if not is_valid:
            reason = "; ".join(errors)
            rejection_id = self._log_rejected_lead(
                conn,
                payload,
                reason,
                missing_fields=missing_fields,
                is_duplicate=False,
                import_batch_id=import_batch_id,
            )
            return None, rejection_id, reason, False

        email = standardize_email(payload.get("email"))
        dup = conn.execute(
            "SELECT lead_id FROM leads WHERE email = ?",
            (email,),
        ).fetchone()
        if dup:
            reason = f"Duplicate lead email '{email}' (existing lead_id={dup['lead_id']})"
            rejection_id = self._log_rejected_lead(
                conn,
                payload,
                reason,
                missing_fields=[],
                is_duplicate=True,
                import_batch_id=import_batch_id,
            )
            return None, rejection_id, reason, True

        first_name = clean_text(payload.get("first_name")).title()
        last_name = clean_text(payload.get("last_name")).title()
        raw_company_name = clean_text(payload.get("company_name"))
        company_name = standardize_company_name(raw_company_name)
        company_domain = clean_text(payload.get("company_domain")).lower() or None
        raw_job_title = clean_text(payload.get("job_title")) or None
        job_title = standardize_job_title(raw_job_title)
        raw_industry = clean_text(payload.get("industry")) or None
        industry = standardize_industry(raw_industry)
        raw_country = clean_text(payload.get("country")) or None
        country = standardize_country(raw_country)
        employee_count, emp_warning = parse_employee_count(payload.get("employee_count"))
        lead_source = clean_text(payload.get("lead_source")) or "Unknown"
        use_case_notes = clean_text(payload.get("use_case_notes"))
        external_lead_id = clean_text(payload.get("external_lead_id")) or None
        is_synthetic = parse_bool(payload.get("is_synthetic"), default=True)
        now = utc_now_iso()

        company_id = self._upsert_company(
            conn,
            company_name=company_name,
            domain=company_domain,
            industry=industry,
            employee_count=employee_count,
            country=country,
            is_synthetic=is_synthetic,
        )

        cur = conn.execute(
            """
            INSERT INTO leads (
                external_lead_id, company_id, first_name, last_name, email,
                raw_job_title, job_title, raw_company_name, company_name, company_domain,
                raw_industry, industry, employee_count, raw_country, country,
                lead_source, use_case_notes, status, is_synthetic, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?)
            """,
            (
                external_lead_id,
                company_id,
                first_name,
                last_name,
                email,
                raw_job_title,
                job_title,
                raw_company_name,
                company_name,
                company_domain,
                raw_industry,
                industry,
                employee_count,
                raw_country,
                country,
                lead_source,
                use_case_notes,
                1 if is_synthetic else 0,
                now,
                now,
            ),
        )
        lead_id = int(cur.lastrowid)

        if emp_warning:
            conn.execute(
                """
                INSERT INTO data_quality_flags (lead_id, issue_type, field_name, severity, details, detected_at)
                VALUES (?, 'invalid_format', 'employee_count', 'medium', ?, ?)
                """,
                (lead_id, emp_warning, now),
            )

        return lead_id, None, None, False

    def create_lead(self, request: LeadCreateRequest) -> LeadResponse:
        """Validate, standardize, deduplicate, and persist a single lead."""
        payload = request.model_dump()
        with self.db.connection() as conn:
            lead_id, rejection_id, error_reason, is_duplicate = self._ingest_single_record(
                conn, payload
            )
        if lead_id is None:
            _, missing_fields, _ = self.validate_raw_payload(payload)
            logger.warning(
                "Lead rejected (duplicate=%s, rejection_id=%s): %s",
                is_duplicate,
                rejection_id,
                error_reason,
            )
            raise LeadValidationError(
                error_reason or "Lead validation failed",
                missing_fields=missing_fields,
                is_duplicate=is_duplicate,
                rejection_id=rejection_id,
            )

        logger.info("Created lead_id=%s (%s)", lead_id, standardize_email(payload.get("email")))
        lead = self.get_lead(lead_id)
        assert lead is not None
        return lead

    def import_csv_content(
        self,
        csv_content: str,
        *,
        import_batch_id: str | None = None,
    ) -> tuple[CSVImportSummary, list[int]]:
        """Import leads from CSV text, deduplicating and recording rejected rows."""
        batch_id = import_batch_id or f"batch-{uuid.uuid4().hex[:10]}"
        reader = csv.DictReader(io.StringIO(csv_content.lstrip("\ufeff")))
        if not reader.fieldnames:
            raise ValueError("CSV content is empty or missing a header row.")

        total_rows = 0
        imported_ids: list[int] = []
        duplicate_count = 0
        invalid_count = 0

        with self.db.connection() as conn:
            for row in reader:
                total_rows += 1
                lead_id, _, _, is_duplicate = self._ingest_single_record(
                    conn, dict(row), import_batch_id=batch_id
                )
                if lead_id is not None:
                    imported_ids.append(lead_id)
                elif is_duplicate:
                    duplicate_count += 1
                else:
                    invalid_count += 1

        rejected_count = duplicate_count + invalid_count
        summary = CSVImportSummary(
            import_batch_id=batch_id,
            total_rows=total_rows,
            imported_count=len(imported_ids),
            rejected_count=rejected_count,
            duplicate_count=duplicate_count,
            invalid_or_incomplete_count=invalid_count,
        )
        logger.info(
            "CSV import %s completed: total=%d imported=%d duplicates=%d invalid=%d",
            batch_id,
            total_rows,
            len(imported_ids),
            duplicate_count,
            invalid_count,
        )
        return summary, imported_ids

    def import_csv_file(self, file_path: Path | str) -> tuple[CSVImportSummary, list[int]]:
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"CSV file not found: {path}")
        content = path.read_text(encoding="utf-8")
        return self.import_csv_content(content)

    def _row_to_lead_response(self, row: sqlite3.Row) -> LeadResponse:
        return LeadResponse(
            lead_id=row["lead_id"],
            external_lead_id=row["external_lead_id"],
            company_id=row["company_id"],
            first_name=row["first_name"],
            last_name=row["last_name"],
            email=row["email"],
            raw_job_title=row["raw_job_title"],
            job_title=row["job_title"],
            decision_maker_category=row["decision_maker_category"],
            raw_company_name=row["raw_company_name"],
            company_name=row["company_name"],
            company_domain=row["company_domain"],
            raw_industry=row["raw_industry"],
            industry=row["industry"],
            industry_category=row["industry_category"],
            employee_count=row["employee_count"],
            company_size_band=row["company_size_band"],
            raw_country=row["raw_country"],
            country=row["country"],
            lead_source=row["lead_source"],
            use_case_notes=row["use_case_notes"],
            status=row["status"],
            completeness_score=float(row["completeness_score"] or 0.0),
            missing_fields=json.loads(row["missing_fields_json"] or "[]"),
            current_score=row["current_score"],
            qualification_category=row["qualification_category"],
            score_explanation=row["score_explanation"],
            qualified_at=row["qualified_at"],
            is_synthetic=bool(row["is_synthetic"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def get_lead(self, lead_id: int) -> LeadResponse | None:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
        return self._row_to_lead_response(row) if row else None

    def get_lead_detail(self, lead_id: int) -> LeadDetailResponse | None:
        with self.db.connection() as conn:
            row = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            if not row:
                return None
            enrichment_rows = conn.execute(
                "SELECT * FROM lead_enrichments WHERE lead_id = ? ORDER BY enrichment_id ASC",
                (lead_id,),
            ).fetchall()
            score_row = conn.execute(
                "SELECT * FROM lead_scores WHERE lead_id = ? ORDER BY score_id DESC LIMIT 1",
                (lead_id,),
            ).fetchone()

        base = self._row_to_lead_response(row)
        enrichments = [
            LeadEnrichmentRecord(
                field_name=e["field_name"],
                enriched_value=e["enriched_value"],
                enrichment_source=e["enrichment_source"],
                verification_status=e["verification_status"],
                confidence_score=float(e["confidence_score"]),
                enriched_at=e["enriched_at"],
            )
            for e in enrichment_rows
        ]
        latest_score = (
            LeadScoreResponse(
                score_id=score_row["score_id"],
                lead_id=score_row["lead_id"],
                industry_fit_score=score_row["industry_fit_score"],
                company_size_fit_score=score_row["company_size_fit_score"],
                job_role_fit_score=score_row["job_role_fit_score"],
                geographic_fit_score=score_row["geographic_fit_score"],
                use_case_fit_score=score_row["use_case_fit_score"],
                total_score=score_row["total_score"],
                qualification_category=score_row["qualification_category"],
                score_explanation=score_row["score_explanation"],
                component_details=json.loads(score_row["component_details_json"] or "{}"),
                scoring_version=score_row["scoring_version"],
                qualified_at=score_row["qualified_at"],
            )
            if score_row
            else None
        )
        return LeadDetailResponse(**base.model_dump(), enrichments=enrichments, latest_score=latest_score)

    def list_leads(
        self,
        *,
        email: str | None = None,
        status: str | None = None,
        qualification_category: str | None = None,
        industry: str | None = None,
        min_score: int | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[LeadResponse]:
        clauses: list[str] = []
        params: list[Any] = []
        if email:
            clauses.append("email = ?")
            params.append(standardize_email(email))
        if status:
            clauses.append("status = ?")
            params.append(status)
        if qualification_category:
            clauses.append("qualification_category = ?")
            params.append(qualification_category)
        if industry:
            clauses.append("industry = ?")
            params.append(industry)
        if min_score is not None:
            clauses.append("current_score >= ?")
            params.append(min_score)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = (
            f"SELECT * FROM leads {where_sql} "
            "ORDER BY COALESCE(current_score, -1) DESC, lead_id ASC LIMIT ? OFFSET ?"
        )
        params.extend([limit, offset])
        with self.db.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_lead_response(r) for r in rows]

    def list_rejected_leads(
        self,
        *,
        import_batch_id: str | None = None,
        duplicates_only: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> list[RejectedLeadResponse]:
        clauses: list[str] = []
        params: list[Any] = []
        if import_batch_id:
            clauses.append("import_batch_id = ?")
            params.append(import_batch_id)
        if duplicates_only:
            clauses.append("is_duplicate = 1")
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"SELECT * FROM rejected_leads {where_sql} ORDER BY rejection_id DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with self.db.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            RejectedLeadResponse(
                rejection_id=r["rejection_id"],
                import_batch_id=r["import_batch_id"],
                external_lead_id=r["external_lead_id"],
                raw_email=r["raw_email"],
                raw_company_name=r["raw_company_name"],
                rejection_reason=r["rejection_reason"],
                missing_fields=json.loads(r["missing_fields_json"] or "[]"),
                is_duplicate=bool(r["is_duplicate"]),
                rejected_at=r["rejected_at"],
            )
            for r in rows
        ]

    def update_lead_status(
        self, lead_id: int, new_status: LeadStatus, note: str | None = None
    ) -> LeadResponse | None:
        now = utc_now_iso()
        with self.db.connection() as conn:
            existing = conn.execute(
                "SELECT status FROM leads WHERE lead_id = ?", (lead_id,)
            ).fetchone()
            if not existing:
                return None
            prev_status = existing["status"]
            conn.execute(
                "UPDATE leads SET status = ?, updated_at = ? WHERE lead_id = ?",
                (new_status, now, lead_id),
            )
            conn.execute(
                """
                INSERT INTO lead_activities (lead_id, activity_type, activity_source, metadata_json, occurred_at)
                VALUES (?, 'status_change', 'api', ?, ?)
                """,
                (
                    lead_id,
                    json.dumps({"from": prev_status, "to": new_status, "note": note or ""}),
                    now,
                ),
            )
        logger.info("Updated lead_id=%s status: %s -> %s", lead_id, prev_status, new_status)
        return self.get_lead(lead_id)
