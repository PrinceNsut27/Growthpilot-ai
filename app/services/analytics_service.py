"""Growth marketing analytics service — single source of truth for all 12 KPIs and charts.

Every metric is computed directly from the SQLite database with explicit zero-denominator
handling (returning ``None`` when underlying denominator data is unavailable).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.database import DatabaseManager
from app.models import CRM_STAGE_LABELS, CRM_STAGE_ORDER

CONTACTED_OR_LATER_STAGES = {"contacted", "replied", "meeting_booked", "converted"}
REPLIED_OR_LATER_STAGES = {"replied", "meeting_booked", "converted"}
MEETING_BOOKED_STAGES = {"meeting_booked", "converted"}
APPROVED_OR_LATER_STAGES = {"approved", "contacted", "replied", "meeting_booked", "converted"}
DRAFTED_OR_LATER_STAGES = {
    "outreach_drafted",
    "approved",
    "contacted",
    "replied",
    "meeting_booked",
    "converted",
}


def safe_pct(numerator: int | float, denominator: int | float) -> float | None:
    """Return rounded percentage (0-100) or ``None`` if denominator is zero."""
    if denominator <= 0:
        return None
    return round((numerator / denominator) * 100.0, 2)


@dataclass
class AnalyticsFilter:
    date_from: str | None = None
    date_to: str | None = None
    industries: list[str] | None = None
    countries: list[str] | None = None
    company_sizes: list[str] | None = None
    lead_sources: list[str] | None = None
    qualification_categories: list[str] | None = None


class AnalyticsService:
    """Computes consistent, auditable B2B growth KPIs and BI breakdowns."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    def get_total_lead_count(self) -> int:
        """Return total unfiltered leads stored in the database."""
        with self.db.connection() as conn:
            row = conn.execute("SELECT COUNT(*) FROM leads").fetchone()
        return int(row[0]) if row else 0

    def get_filter_options(self) -> dict[str, list[str]]:
        """Return distinct filter values present in the database."""
        with self.db.connection() as conn:
            industries = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT industry FROM leads WHERE industry IS NOT NULL AND TRIM(industry) != '' ORDER BY industry"
                ).fetchall()
            ]
            countries = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT country FROM leads WHERE country IS NOT NULL AND TRIM(country) != '' ORDER BY country"
                ).fetchall()
            ]
            company_sizes = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT company_size_band FROM leads WHERE company_size_band IS NOT NULL AND TRIM(company_size_band) != '' ORDER BY company_size_band"
                ).fetchall()
            ]
            sources = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT lead_source FROM leads WHERE lead_source IS NOT NULL AND TRIM(lead_source) != '' ORDER BY lead_source"
                ).fetchall()
            ]
            categories = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT qualification_category FROM leads WHERE qualification_category IS NOT NULL AND TRIM(qualification_category) != '' ORDER BY qualification_category"
                ).fetchall()
            ]
        return {
            "industries": industries,
            "countries": countries,
            "company_sizes": company_sizes,
            "lead_sources": sources,
            "qualification_categories": categories,
        }

    def fetch_filtered_leads(self, flt: AnalyticsFilter | None = None) -> list[dict[str, Any]]:
        """Query leads matching the provided filters along with draft & approval flags."""
        flt = flt or AnalyticsFilter()
        clauses: list[str] = []
        params: list[Any] = []

        if flt.date_from:
            clauses.append("substr(l.created_at, 1, 10) >= ?")
            params.append(flt.date_from[:10])
        if flt.date_to:
            clauses.append("substr(l.created_at, 1, 10) <= ?")
            params.append(flt.date_to[:10])
        if flt.industries:
            placeholders = ",".join("?" for _ in flt.industries)
            clauses.append(f"l.industry IN ({placeholders})")
            params.extend(flt.industries)
        if flt.countries:
            placeholders = ",".join("?" for _ in flt.countries)
            clauses.append(f"l.country IN ({placeholders})")
            params.extend(flt.countries)
        if flt.company_sizes:
            placeholders = ",".join("?" for _ in flt.company_sizes)
            clauses.append(f"l.company_size_band IN ({placeholders})")
            params.extend(flt.company_sizes)
        if flt.lead_sources:
            placeholders = ",".join("?" for _ in flt.lead_sources)
            clauses.append(f"l.lead_source IN ({placeholders})")
            params.extend(flt.lead_sources)
        if flt.qualification_categories:
            placeholders = ",".join("?" for _ in flt.qualification_categories)
            clauses.append(f"l.qualification_category IN ({placeholders})")
            params.extend(flt.qualification_categories)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        query = f"""
            SELECT
                l.*,
                (SELECT COUNT(*) FROM ai_personalizations p WHERE p.lead_id = l.lead_id) AS draft_count,
                (SELECT COUNT(*) FROM ai_personalizations p WHERE p.lead_id = l.lead_id AND p.approval_status = 'approved') AS approved_draft_count
            FROM leads l
            {where_sql}
            ORDER BY COALESCE(l.current_score, -1) DESC, l.lead_id ASC
        """
        with self.db.connection() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    def get_dashboard_metrics(self, flt: AnalyticsFilter | None = None) -> dict[str, Any]:
        """Compute all 12 Phase 4 KPIs and structured datasets for Plotly visualizations."""
        leads = self.fetch_filtered_leads(flt)
        total_leads = len(leads)

        enriched_leads = sum(
            1
            for r in leads
            if r.get("industry_category") is not None
            or r.get("decision_maker_category") is not None
        )
        qualified_leads_list = [
            r
            for r in leads
            if r.get("current_score") is not None and r.get("qualification_category") is not None
        ]
        qualified_leads = len(qualified_leads_list)
        high_fit_leads = sum(
            1 for r in qualified_leads_list if r.get("qualification_category") == "High Fit"
        )
        medium_fit_leads = sum(
            1 for r in qualified_leads_list if r.get("qualification_category") == "Medium Fit"
        )
        low_fit_leads = sum(
            1 for r in qualified_leads_list if r.get("qualification_category") == "Low Fit"
        )

        avg_icp_score = (
            round(
                sum(int(r["current_score"]) for r in qualified_leads_list) / qualified_leads,
                2,
            )
            if qualified_leads > 0
            else None
        )

        leads_with_draft = sum(
            1
            for r in leads
            if (r.get("draft_count") or 0) > 0 or r.get("status") in DRAFTED_OR_LATER_STAGES
        )
        approved_leads = sum(
            1
            for r in leads
            if (r.get("approved_draft_count") or 0) > 0
            or r.get("status") in APPROVED_OR_LATER_STAGES
        )
        contacted_leads = sum(1 for r in leads if r.get("status") in CONTACTED_OR_LATER_STAGES)
        replied_leads = sum(1 for r in leads if r.get("status") in REPLIED_OR_LATER_STAGES)
        meetings_booked = sum(1 for r in leads if r.get("status") in MEETING_BOOKED_STAGES)

        # KPI 1–6, 11, 12 scalar summary
        kpis = {
            "total_leads_captured": total_leads,
            "enriched_leads": enriched_leads,
            "qualified_leads": qualified_leads,
            "high_fit_leads": high_fit_leads,
            "medium_fit_leads": medium_fit_leads,
            "low_fit_leads": low_fit_leads,
            "high_fit_lead_percentage": safe_pct(high_fit_leads, total_leads),
            "average_icp_score": avg_icp_score,
            "lead_qualification_rate": safe_pct(qualified_leads, total_leads),
            "outreach_draft_generation_rate": safe_pct(leads_with_draft, qualified_leads),
            "leads_with_draft": leads_with_draft,
            "contacted_leads": contacted_leads,
            "meetings_booked": meetings_booked,
            "meeting_booking_rate": safe_pct(meetings_booked, contacted_leads),
            "synthetic_lead_count": sum(1 for r in leads if r.get("is_synthetic")),
        }

        # KPI 7: Lead source performance
        source_buckets: dict[str, list[dict[str, Any]]] = {}
        for r in leads:
            src = r.get("lead_source") or "Unknown"
            source_buckets.setdefault(src, []).append(r)
        lead_source_performance = []
        for src, items in sorted(source_buckets.items(), key=lambda kv: -len(kv[1])):
            src_total = len(items)
            src_scored = [x for x in items if x.get("current_score") is not None]
            src_high = sum(1 for x in src_scored if x.get("qualification_category") == "High Fit")
            src_contacted = sum(1 for x in items if x.get("status") in CONTACTED_OR_LATER_STAGES)
            src_meetings = sum(1 for x in items if x.get("status") in MEETING_BOOKED_STAGES)
            lead_source_performance.append(
                {
                    "lead_source": src,
                    "total_leads": src_total,
                    "qualified_leads": len(src_scored),
                    "high_fit_leads": src_high,
                    "high_fit_rate": safe_pct(src_high, src_total),
                    "qualification_rate": safe_pct(len(src_scored), src_total),
                    "avg_icp_score": (
                        round(sum(int(x["current_score"]) for x in src_scored) / len(src_scored), 2)
                        if src_scored
                        else None
                    ),
                    "contacted_leads": src_contacted,
                    "meetings_booked": src_meetings,
                    "meeting_booking_rate": safe_pct(src_meetings, src_contacted),
                }
            )

        # KPI 8: Industry-wise lead distribution & qualification
        industry_buckets: dict[str, list[dict[str, Any]]] = {}
        for r in leads:
            ind = r.get("industry") or "Unknown"
            industry_buckets.setdefault(ind, []).append(r)
        industry_distribution = []
        for ind, items in sorted(industry_buckets.items(), key=lambda kv: -len(kv[1])):
            ind_scored = [x for x in items if x.get("current_score") is not None]
            industry_distribution.append(
                {
                    "industry": ind,
                    "total_leads": len(items),
                    "high_fit": sum(1 for x in ind_scored if x.get("qualification_category") == "High Fit"),
                    "medium_fit": sum(1 for x in ind_scored if x.get("qualification_category") == "Medium Fit"),
                    "low_fit": sum(1 for x in ind_scored if x.get("qualification_category") == "Low Fit"),
                    "unqualified": len(items) - len(ind_scored),
                    "avg_icp_score": (
                        round(sum(int(x["current_score"]) for x in ind_scored) / len(ind_scored), 2)
                        if ind_scored
                        else None
                    ),
                }
            )

        # KPI 9: Decision-maker distribution
        dm_buckets: dict[str, int] = {}
        for r in leads:
            dm = r.get("decision_maker_category") or "Unknown"
            dm_buckets[dm] = dm_buckets.get(dm, 0) + 1
        decision_maker_distribution = [
            {
                "decision_maker_category": dm,
                "count": cnt,
                "share_pct": safe_pct(cnt, total_leads),
            }
            for dm, cnt in sorted(dm_buckets.items(), key=lambda kv: -kv[1])
        ]

        # KPI 10: Lead funnel conversion
        raw_funnel = [
            ("Captured", total_leads),
            ("Enriched", enriched_leads),
            ("Qualified", qualified_leads),
            ("Outreach Drafted", leads_with_draft),
            ("Approved", approved_leads),
            ("Contacted", contacted_leads),
            ("Replied", replied_leads),
            ("Meeting Booked", meetings_booked),
        ]
        lead_funnel = []
        prev_count: int | None = None
        for stage_name, cnt in raw_funnel:
            lead_funnel.append(
                {
                    "stage": stage_name,
                    "count": cnt,
                    "conversion_from_previous_pct": (
                        100.0 if prev_count is None and cnt > 0 else safe_pct(cnt, prev_count or 0)
                    ),
                    "conversion_from_top_pct": safe_pct(cnt, total_leads),
                }
            )
            prev_count = cnt

        # Lead status breakdown across all 9 CRM stages
        status_counts: dict[str, int] = {stage: 0 for stage in CRM_STAGE_ORDER}
        for r in leads:
            st = r.get("status") or "new"
            status_counts[st] = status_counts.get(st, 0) + 1
        status_breakdown = [
            {
                "status_key": st,
                "status_label": CRM_STAGE_LABELS.get(st, st.title()),
                "count": cnt,
            }
            for st, cnt in status_counts.items()
            if st in CRM_STAGE_ORDER or cnt > 0
        ]

        # High-fit vs Low-fit comparison
        fit_comparison = [
            {"category": "High Fit", "count": high_fit_leads},
            {"category": "Medium Fit", "count": medium_fit_leads},
            {"category": "Low Fit", "count": low_fit_leads},
        ]

        # Score distribution values
        score_values = [int(r["current_score"]) for r in qualified_leads_list]

        return {
            "kpis": kpis,
            "lead_source_performance": lead_source_performance,
            "industry_distribution": industry_distribution,
            "decision_maker_distribution": decision_maker_distribution,
            "lead_funnel": lead_funnel,
            "status_breakdown": status_breakdown,
            "fit_comparison": fit_comparison,
            "score_values": score_values,
            "leads": leads,
        }

    def get_data_hygiene_summary(self) -> dict[str, int]:
        """Return total rejected, duplicate, and invalid/incomplete counts for hygiene visibility."""
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total_rejected,
                    COALESCE(SUM(CASE WHEN is_duplicate = 1 THEN 1 ELSE 0 END), 0) AS duplicates,
                    COALESCE(SUM(CASE WHEN is_duplicate = 0 THEN 1 ELSE 0 END), 0) AS invalid_or_incomplete
                FROM rejected_leads
                """
            ).fetchone()
        return {
            "total_rejected": int(row["total_rejected"]),
            "duplicates": int(row["duplicates"]),
            "invalid_or_incomplete": int(row["invalid_or_incomplete"]),
        }
