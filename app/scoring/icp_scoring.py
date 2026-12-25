"""Configurable, transparent 100-point ICP lead scoring engine for GrowthPilot AI."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.config import SCORING_CONFIG_PATH
from app.database import DatabaseManager
from app.models import LeadScoreResponse
from app.services.enrichment_service import (
    EnrichmentService,
    classify_decision_maker,
    group_company_size,
)

logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def load_scoring_config(config_path: Path | None = None) -> dict[str, Any]:
    path = config_path or SCORING_CONFIG_PATH
    return json.loads(path.read_text(encoding="utf-8"))


class ICPScoringEngine:
    """Evaluates B2B leads against a configurable 100-point Ideal Customer Profile rubric."""

    def __init__(
        self,
        db: DatabaseManager | None = None,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.db = db
        self.config = config or load_scoring_config()
        self._validate_config(self.config)

    @staticmethod
    def _validate_config(config: dict[str, Any]) -> None:
        weights = config.get("weights", {})
        total_weight = sum(weights.values())
        if total_weight != 100:
            raise ValueError(f"ICP scoring weights must sum to 100, got {total_weight}")

    def score_lead_dict(self, lead: dict[str, Any]) -> dict[str, Any]:
        """Compute deterministic 100-point ICP score breakdown for a lead dictionary."""
        weights = self.config["weights"]
        thresholds = self.config["thresholds"]

        # 1. Industry Fit (default max 25)
        industry = lead.get("industry") or ""
        raw_ind_score = self.config["industry_scores"].get(industry, 0)
        industry_fit = min(raw_ind_score, weights["industry_fit"])
        industry_reason = (
            f"Industry '{industry}' scored {industry_fit}/{weights['industry_fit']}"
            if industry
            else f"Industry missing (0/{weights['industry_fit']})"
        )

        # 2. Company Size Fit (default max 20)
        size_band = lead.get("company_size_band") or group_company_size(lead.get("employee_count"))
        raw_size_score = self.config["company_size_scores"].get(size_band, 0)
        company_size_fit = min(raw_size_score, weights["company_size_fit"])
        size_reason = (
            f"Size band '{size_band}' scored {company_size_fit}/{weights['company_size_fit']}"
        )

        # 3. Job Role & Decision-Making Authority (default max 25)
        dm_category = lead.get("decision_maker_category") or classify_decision_maker(
            lead.get("job_title")
        )
        raw_role_score = self.config["decision_maker_scores"].get(dm_category, 0)
        job_role_fit = min(raw_role_score, weights["job_role_fit"])
        role_reason = (
            f"Role category '{dm_category}' ({lead.get('job_title') or 'Unknown'}) "
            f"scored {job_role_fit}/{weights['job_role_fit']}"
        )

        # 4. Geographic Fit (default max 10)
        country = lead.get("country") or ""
        raw_geo_score = self.config["geographic_scores"].get(country, 3 if country else 0)
        geographic_fit = min(raw_geo_score, weights["geographic_fit"])
        geo_reason = (
            f"Country '{country}' scored {geographic_fit}/{weights['geographic_fit']}"
            if country
            else f"Country missing (0/{weights['geographic_fit']})"
        )

        # 5. Business Use-Case Fit (default max 20: source intent up to 10 + use-case signals up to 10)
        lead_source = lead.get("lead_source") or "Unknown"
        source_points = self.config["use_case_source_scores"].get(lead_source, 4)
        notes = (lead.get("use_case_notes") or "").lower()
        kw_cfg = self.config["use_case_keywords"]

        if any(neg in notes for neg in kw_cfg.get("negative_intent", [])):
            notes_points = 0
            notes_label = "low/non-buyer intent detected in notes"
        elif any(hi in notes for hi in kw_cfg.get("high_intent", [])):
            notes_points = 10
            notes_label = "strong workflow automation use-case match"
        elif any(med in notes for med in kw_cfg.get("medium_intent", [])):
            notes_points = 6
            notes_label = "moderate operational interest in notes"
        elif notes.strip():
            notes_points = 4
            notes_label = "general business inquiry"
        else:
            notes_points = 2
            notes_label = "no explicit use-case notes provided"

        use_case_fit = min(source_points + notes_points, weights["use_case_fit"])
        use_case_reason = (
            f"Use-case & intent ({lead_source} +{source_points}, {notes_label} +{notes_points}) "
            f"scored {use_case_fit}/{weights['use_case_fit']}"
        )

        total_score = (
            industry_fit
            + company_size_fit
            + job_role_fit
            + geographic_fit
            + use_case_fit
        )

        if total_score >= thresholds["high_fit_min"]:
            category = "High Fit"
        elif total_score >= thresholds["medium_fit_min"]:
            category = "Medium Fit"
        else:
            category = "Low Fit"

        explanation = (
            f"{category} ({total_score}/100): "
            f"{industry_reason}; {size_reason}; {role_reason}; {geo_reason}; {use_case_reason}."
        )

        return {
            "industry_fit_score": industry_fit,
            "company_size_fit_score": company_size_fit,
            "job_role_fit_score": job_role_fit,
            "geographic_fit_score": geographic_fit,
            "use_case_fit_score": use_case_fit,
            "total_score": total_score,
            "qualification_category": category,
            "score_explanation": explanation,
            "component_details": {
                "industry": {"score": industry_fit, "max": weights["industry_fit"], "reason": industry_reason},
                "company_size": {"score": company_size_fit, "max": weights["company_size_fit"], "reason": size_reason},
                "job_role": {"score": job_role_fit, "max": weights["job_role_fit"], "reason": role_reason},
                "geographic": {"score": geographic_fit, "max": weights["geographic_fit"], "reason": geo_reason},
                "use_case": {"score": use_case_fit, "max": weights["use_case_fit"], "reason": use_case_reason},
            },
            "scoring_version": self.config.get("version", "v1.0"),
            "qualified_at": utc_now_iso(),
        }

    def score_lead(self, lead_id: int, *, auto_enrich: bool = True) -> LeadScoreResponse:
        """Score a persisted lead and save its breakdown and timestamp to the database."""
        if self.db is None:
            raise RuntimeError("DatabaseManager is required for persisted scoring.")

        with self.db.connection() as conn:
            lead_row = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            if not lead_row:
                raise LookupError(f"Lead {lead_id} not found")
            needs_enrichment = (
                auto_enrich
                and (
                    lead_row["company_size_band"] is None
                    or lead_row["decision_maker_category"] is None
                )
            )

        if needs_enrichment:
            EnrichmentService(self.db).enrich_lead(lead_id)

        with self.db.connection() as conn:
            lead_row = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (lead_id,)).fetchone()
            assert lead_row is not None
            result = self.score_lead_dict(dict(lead_row))

            cur = conn.execute(
                """
                INSERT INTO lead_scores (
                    lead_id, industry_fit_score, company_size_fit_score, job_role_fit_score,
                    geographic_fit_score, use_case_fit_score, total_score, qualification_category,
                    score_explanation, component_details_json, scoring_version, qualified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    lead_id,
                    result["industry_fit_score"],
                    result["company_size_fit_score"],
                    result["job_role_fit_score"],
                    result["geographic_fit_score"],
                    result["use_case_fit_score"],
                    result["total_score"],
                    result["qualification_category"],
                    result["score_explanation"],
                    json.dumps(result["component_details"]),
                    result["scoring_version"],
                    result["qualified_at"],
                ),
            )
            score_id = int(cur.lastrowid)

            next_status = (
                "qualified"
                if lead_row["status"] in {"new", "enriched"}
                else lead_row["status"]
            )
            conn.execute(
                """
                UPDATE leads
                SET current_score = ?,
                    qualification_category = ?,
                    score_explanation = ?,
                    qualified_at = ?,
                    status = ?,
                    updated_at = ?
                WHERE lead_id = ?
                """,
                (
                    result["total_score"],
                    result["qualification_category"],
                    result["score_explanation"],
                    result["qualified_at"],
                    next_status,
                    result["qualified_at"],
                    lead_id,
                ),
            )

        logger.info(
            "Scored lead_id=%s: %s (%d/100)",
            lead_id,
            result["qualification_category"],
            result["total_score"],
        )
        return LeadScoreResponse(score_id=score_id, lead_id=lead_id, **result)

    def score_all(self, lead_ids: list[int] | None = None) -> dict[str, int]:
        if self.db is None:
            raise RuntimeError("DatabaseManager is required for batch scoring.")
        if lead_ids is None:
            with self.db.connection() as conn:
                rows = conn.execute("SELECT lead_id FROM leads ORDER BY lead_id ASC").fetchall()
                lead_ids = [int(r["lead_id"]) for r in rows]

        counts = {"High Fit": 0, "Medium Fit": 0, "Low Fit": 0}
        for lid in lead_ids:
            scored = self.score_lead(lid)
            counts[scored.qualification_category] += 1
        return counts
