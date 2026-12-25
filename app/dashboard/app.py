"""GrowthPilot AI — B2B Growth & Lead Intelligence Dashboard.

Launch locally:
    streamlit run app/dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import SYNTHETIC_CSV_PATH  # noqa: E402
from app.crm.service import CRMService  # noqa: E402
from app.dashboard.charts import (  # noqa: E402
    build_conversion_by_source_chart,
    build_decision_maker_chart,
    build_high_vs_low_fit_chart,
    build_icp_score_distribution_chart,
    build_industry_qualification_chart,
    build_qualification_funnel_chart,
    build_source_comparison_chart,
    build_status_breakdown_chart,
)
from app.database import DatabaseManager  # noqa: E402
from app.models import CRM_STAGE_LABELS, CRM_STAGE_ORDER  # noqa: E402
from app.personalization.service import PersonalizationService  # noqa: E402
from app.scoring.icp_scoring import ICPScoringEngine  # noqa: E402
from app.services.analytics_service import AnalyticsFilter, AnalyticsService  # noqa: E402
from app.services.enrichment_service import EnrichmentService  # noqa: E402
from app.services.lead_service import LeadService  # noqa: E402

SAAS_CSS = """
<style>
    .stApp, .stApp p, .stApp span, .stApp label, .stApp li, .stApp div {
        color: #0F172A;
    }
    .stApp {
        background-color: #F8FAFC;
    }
    header[data-testid="stHeader"] {
        background-color: #F8FAFC;
    }
    section[data-testid="stSidebar"] {
        background-color: #FFFFFF;
        border-right: 1px solid #CBD5E1;
    }
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] h4,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] span {
        color: #0F172A !important;
    }
    section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] label,
    section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p {
        color: #1E293B !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
    }
    section[data-testid="stSidebar"] [data-baseweb="select"] > div,
    section[data-testid="stSidebar"] input {
        background-color: #FFFFFF !important;
        color: #0F172A !important;
        border-color: #CBD5E1 !important;
    }
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 14px 18px;
    }
    div[data-testid="stMetricLabel"], div[data-testid="stMetricLabel"] p {
        color: #334155 !important;
        font-size: 0.86rem !important;
        font-weight: 600 !important;
    }
    div[data-testid="stMetricValue"], div[data-testid="stMetricValue"] div {
        color: #0F172A !important;
        font-size: 1.65rem !important;
        font-weight: 700 !important;
    }
    div[data-testid="stCaptionContainer"] p {
        color: #475569 !important;
    }
    .gp-header {
        font-size: 1.65rem;
        font-weight: 700;
        color: #0F172A;
        margin-bottom: 2px;
    }
    .gp-subtitle {
        font-size: 0.94rem;
        color: #475569;
        margin-bottom: 12px;
    }
    .gp-badge {
        display: inline-block;
        padding: 3px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 600;
        background-color: #EFF6FF;
        color: #1D4ED8 !important;
        border: 1px solid #BFDBFE;
        margin-bottom: 14px;
    }
    .gp-empty-card {
        background-color: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 10px;
        padding: 20px 24px;
        margin-bottom: 18px;
    }
    .gp-empty-title {
        font-size: 1.08rem;
        font-weight: 600;
        color: #0F172A;
        margin-bottom: 6px;
    }
    .gp-empty-body {
        font-size: 0.92rem;
        color: #334155;
        margin-bottom: 0;
    }
</style>
"""


def fmt_pct(value: float | None) -> str:
    return f"{value:.1f}%" if value is not None else "N/A"


def fmt_score(value: float | None) -> str:
    return f"{value:.1f} / 100" if value is not None else "N/A"


def score_pending_leads(db: DatabaseManager) -> int:
    """Enrich and score any stored leads that do not yet have a Lead Fit Score."""
    with db.connection() as conn:
        rows = conn.execute(
            """
            SELECT lead_id FROM leads
            WHERE current_score IS NULL OR qualification_category IS NULL
            ORDER BY lead_id ASC
            """
        ).fetchall()
    pending_ids = [int(r["lead_id"]) for r in rows]
    if not pending_ids:
        return 0
    EnrichmentService(db).enrich_all(pending_ids)
    ICPScoringEngine(db).score_all(pending_ids)
    return len(pending_ids)


def load_sample_leads(db: DatabaseManager) -> tuple[int, int]:
    """Import, enrich, and score the bundled sample leads dataset."""
    lead_service = LeadService(db)
    summary, imported_ids = lead_service.import_csv_file(SYNTHETIC_CSV_PATH)
    if imported_ids:
        EnrichmentService(db).enrich_all(imported_ids)
        ICPScoringEngine(db).score_all(imported_ids)
    score_pending_leads(db)
    return summary.imported_count, summary.rejected_count


def render_empty_workspace_state(db: DatabaseManager) -> None:
    """Display clean onboarding guidance when no leads are stored yet."""
    st.markdown(
        """
        <div class="gp-empty-card">
            <div class="gp-empty-title">Your workspace is ready. Add leads to get started.</div>
            <p class="gp-empty-body">
                Upload a CSV lead list below or load sample leads to explore lead scoring,
                pipeline tracking, and outreach review.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_sample, col_csv = st.columns(2)
    with col_sample:
        if SYNTHETIC_CSV_PATH.exists():
            st.markdown("**Start with Sample Leads**")
            st.caption(
                "Sample records are generated for demonstration and are not real prospects."
            )
            if st.button("Load Sample Leads", type="primary", key="empty_load_sample"):
                with st.spinner("Loading and scoring sample leads..."):
                    imported, rejected = load_sample_leads(db)
                st.success(
                    f"Loaded and scored {imported} sample leads ({rejected} invalid or duplicate rows skipped)."
                )
                st.rerun()
        else:
            st.info("Sample lead file is not available in this workspace.")

    with col_csv:
        st.markdown("**Import Leads from CSV**")
        uploaded = st.file_uploader(
            "Upload a CSV file (columns: first_name, email, company_name)",
            type=["csv"],
            key="empty_csv_uploader",
        )
        if uploaded is not None and st.button("Import CSV", key="empty_import_btn"):
            csv_text = uploaded.getvalue().decode("utf-8", errors="replace")
            try:
                with st.spinner("Importing and scoring leads..."):
                    summary, imported_ids = LeadService(db).import_csv_content(csv_text)
                    if imported_ids:
                        EnrichmentService(db).enrich_all(imported_ids)
                        ICPScoringEngine(db).score_all(imported_ids)
                st.success(
                    f"Imported {summary.imported_count} leads "
                    f"({summary.rejected_count} skipped as duplicate or invalid)."
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def main() -> None:
    st.set_page_config(
        page_title="GrowthPilot AI",
        page_icon="📈",
        layout="wide",
    )
    st.markdown(SAAS_CSS, unsafe_allow_html=True)

    db = DatabaseManager()
    db.init_db()
    analytics = AnalyticsService(db)
    lead_service = LeadService(db)
    personalization_service = PersonalizationService(db)
    crm_service = CRMService(db)

    total_leads_in_db = analytics.get_total_lead_count()
    if total_leads_in_db > 0:
        with st.spinner("Updating lead scores..."):
            score_pending_leads(db)

    # Sidebar Navigation & Filters
    st.sidebar.markdown("### GrowthPilot AI")
    section = st.sidebar.radio(
        "Workspace",
        [
            "Overview",
            "Lead Performance",
            "Lead Journey",
            "Lead Management",
            "AI Email Assistant",
        ],
        label_visibility="collapsed",
    )

    st.sidebar.divider()
    st.sidebar.markdown("#### Filters")
    opts = analytics.get_filter_options()

    selected_sources = st.sidebar.multiselect(
        "Acquisition Source",
        options=opts["lead_sources"],
        placeholder="All sources",
    )
    selected_industries = st.sidebar.multiselect(
        "Industry",
        options=opts["industries"],
        placeholder="All industries",
    )
    selected_sizes = st.sidebar.multiselect(
        "Company Size",
        options=opts["company_sizes"],
        placeholder="All sizes",
    )
    selected_categories = st.sidebar.multiselect(
        "Lead Category",
        options=opts["qualification_categories"],
        placeholder="All categories",
    )
    selected_countries = st.sidebar.multiselect(
        "Country",
        options=opts["countries"],
        placeholder="All countries",
    )

    use_date_filter = st.sidebar.checkbox("Filter by date", value=False)
    date_from = None
    date_to = None
    if use_date_filter:
        c1, c2 = st.sidebar.columns(2)
        date_from = c1.date_input("From").isoformat()
        date_to = c2.date_input("To").isoformat()

    # Sidebar Data Import
    st.sidebar.divider()
    with st.sidebar.expander("Data & Imports"):
        sb_upload = st.file_uploader("Upload CSV", type=["csv"], key="sidebar_csv_uploader")
        if sb_upload is not None and st.button("Import CSV", key="sidebar_import_btn"):
            csv_text = sb_upload.getvalue().decode("utf-8", errors="replace")
            try:
                with st.spinner("Importing and scoring leads..."):
                    summary, imported_ids = lead_service.import_csv_content(csv_text)
                    if imported_ids:
                        EnrichmentService(db).enrich_all(imported_ids)
                        ICPScoringEngine(db).score_all(imported_ids)
                st.success(
                    f"Imported {summary.imported_count} leads ({summary.rejected_count} skipped)."
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))

        if total_leads_in_db == 0 and SYNTHETIC_CSV_PATH.exists():
            if st.button("Load Sample Leads", key="sidebar_load_sample"):
                with st.spinner("Loading and scoring sample leads..."):
                    imported, _ = load_sample_leads(db)
                st.success(f"Loaded {imported} sample leads.")
                st.rerun()

        st.caption("Sample records are generated for demonstration and are not real prospects.")

    flt = AnalyticsFilter(
        date_from=date_from,
        date_to=date_to,
        industries=selected_industries or None,
        countries=selected_countries or None,
        company_sizes=selected_sizes or None,
        lead_sources=selected_sources or None,
        qualification_categories=selected_categories or None,
    )
    data = analytics.get_dashboard_metrics(flt)
    kpis = data["kpis"]

    # Page Header
    st.markdown(f'<div class="gp-header">{section}</div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="gp-subtitle">B2B Growth &amp; Lead Intelligence Platform</div>',
        unsafe_allow_html=True,
    )
    if kpis["synthetic_lead_count"] > 0:
        st.markdown(
            '<span class="gp-badge">Sample Workspace Data</span>',
            unsafe_allow_html=True,
        )

    # Empty Workspace State
    if total_leads_in_db == 0:
        render_empty_workspace_state(db)
        return

    # Empty Filtered Result State
    if kpis["total_leads_captured"] == 0:
        st.info("No leads match your current filters.")
        return

    # -------------------------------------------------------------------------
    # 1. OVERVIEW
    # -------------------------------------------------------------------------
    if section == "Overview":
        r1 = st.columns(3)
        r1[0].metric("Total Leads", f"{kpis['total_leads_captured']:,}")
        r1[1].metric("Qualified Leads", f"{kpis['qualified_leads']:,}")
        r1[2].metric("High-Fit Leads", f"{kpis['high_fit_leads']:,}")

        r2 = st.columns(3)
        r2[0].metric("Average Lead Score", fmt_score(kpis["average_icp_score"]))
        r2[1].metric("Meetings Booked", f"{kpis['meetings_booked']:,}")
        r2[2].metric("Lead Qualification Rate", fmt_pct(kpis["lead_qualification_rate"]))

        st.write("")
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(
                build_source_comparison_chart(data["lead_source_performance"]),
                use_container_width=True,
            )
        with c2:
            st.plotly_chart(
                build_high_vs_low_fit_chart(data["fit_comparison"]),
                use_container_width=True,
            )

    # -------------------------------------------------------------------------
    # 2. LEAD PERFORMANCE
    # -------------------------------------------------------------------------
    elif section == "Lead Performance":
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(
                build_source_comparison_chart(data["lead_source_performance"]),
                use_container_width=True,
            )
            st.plotly_chart(
                build_conversion_by_source_chart(data["lead_source_performance"]),
                use_container_width=True,
            )
        with c2:
            st.plotly_chart(
                build_industry_qualification_chart(data["industry_distribution"]),
                use_container_width=True,
            )
            st.plotly_chart(
                build_high_vs_low_fit_chart(data["fit_comparison"]),
                use_container_width=True,
            )

        c3, c4 = st.columns(2)
        with c3:
            st.plotly_chart(
                build_icp_score_distribution_chart(data["score_values"]),
                use_container_width=True,
            )
        with c4:
            st.plotly_chart(
                build_decision_maker_chart(data["decision_maker_distribution"]),
                use_container_width=True,
            )

        if data["lead_source_performance"]:
            st.markdown("#### Performance by Acquisition Source")
            perf_df = pd.DataFrame(data["lead_source_performance"]).rename(
                columns={
                    "lead_source": "Source",
                    "total_leads": "Total Leads",
                    "qualified_leads": "Qualified",
                    "high_fit_leads": "High-Fit",
                    "high_fit_rate": "High-Fit %",
                    "qualification_rate": "Qualification %",
                    "avg_icp_score": "Avg Lead Score",
                    "meetings_booked": "Meetings Booked",
                    "meeting_booking_rate": "Meeting Rate %",
                }
            )
            st.dataframe(perf_df, use_container_width=True, hide_index=True)

    # -------------------------------------------------------------------------
    # 3. LEAD JOURNEY
    # -------------------------------------------------------------------------
    elif section == "Lead Journey":
        funnel_map = {f["stage"]: f["count"] for f in data["lead_funnel"]}
        stage_cols = st.columns(6)
        stage_cols[0].metric("New Leads", f"{funnel_map.get('Captured', 0):,}")
        stage_cols[1].metric("Enriched", f"{funnel_map.get('Enriched', 0):,}")
        stage_cols[2].metric("Qualified", f"{funnel_map.get('Qualified', 0):,}")
        stage_cols[3].metric("Outreach Drafted", f"{funnel_map.get('Outreach Drafted', 0):,}")
        stage_cols[4].metric("Contacted", f"{funnel_map.get('Contacted', 0):,}")
        stage_cols[5].metric("Meetings Booked", f"{funnel_map.get('Meeting Booked', 0):,}")

        st.write("")
        c1, c2 = st.columns(2)
        with c1:
            st.plotly_chart(
                build_qualification_funnel_chart(data["lead_funnel"]),
                use_container_width=True,
            )
        with c2:
            st.plotly_chart(
                build_status_breakdown_chart(data["status_breakdown"]),
                use_container_width=True,
            )

        r_extra = st.columns(2)
        r_extra[0].metric(
            "Outreach Draft Rate",
            fmt_pct(kpis["outreach_draft_generation_rate"]),
        )
        r_extra[1].metric(
            "Meeting Booking Rate",
            fmt_pct(kpis["meeting_booking_rate"]),
        )

    # -------------------------------------------------------------------------
    # 4. LEAD MANAGEMENT
    # -------------------------------------------------------------------------
    elif section == "Lead Management":
        s_col, score_col = st.columns([2, 1])
        search_query = s_col.text_input(
            "Search leads",
            placeholder="Search by name, company, job title, or email...",
        ).strip().lower()
        min_score = score_col.slider("Minimum Lead Score", 0, 100, 0)

        filtered_leads = [
            r
            for r in data["leads"]
            if (r.get("current_score") or 0) >= min_score
            and (
                not search_query
                or search_query in f"{r['first_name']} {r['last_name']}".lower()
                or search_query in (r.get("company_name") or "").lower()
                or search_query in (r.get("job_title") or "").lower()
                or search_query in (r.get("email") or "").lower()
            )
        ]

        if not filtered_leads:
            st.info("No leads match your current filters.")
        else:
            table_df = pd.DataFrame(
                [
                    {
                        "Name": f"{r['first_name']} {r['last_name']}".strip(),
                        "Company": r["company_name"],
                        "Job Title": r.get("job_title") or "—",
                        "Industry": r.get("industry") or "—",
                        "Lead Score": r.get("current_score"),
                        "Lead Category": r.get("qualification_category") or "Pending",
                        "Current Status": CRM_STAGE_LABELS.get(r["status"], r["status"]),
                    }
                    for r in filtered_leads
                ]
            )
            st.dataframe(table_df, use_container_width=True, hide_index=True, height=320)

            st.divider()
            options = {
                f"{r['first_name']} {r['last_name']} — {r['company_name']} (Score: {r.get('current_score')})": r[
                    "lead_id"
                ]
                for r in filtered_leads
            }
            selected_label = st.selectbox("Select a lead to view or update", list(options.keys()))
            lead_id = options[selected_label]
            detail = lead_service.get_lead_detail(lead_id)

            if detail:
                left, right = st.columns([1.3, 1])
                with left:
                    st.markdown(f"#### {detail.first_name} {detail.last_name}")
                    st.caption(f"{detail.job_title or 'Role not provided'} · {detail.company_name}")
                    st.write(
                        f"**Email:** {detail.email}  \n"
                        f"**Industry:** {detail.industry or '—'}  \n"
                        f"**Company Size:** {detail.employee_count or '—'} ({detail.company_size_band or 'Unknown'})  \n"
                        f"**Country:** {detail.country or '—'}  \n"
                        f"**Source:** {detail.lead_source}"
                    )
                    if detail.score_explanation:
                        st.markdown("**Lead Fit Score Summary**")
                        st.info(detail.score_explanation)

                    st.markdown("**Update Status**")
                    idx = (
                        CRM_STAGE_ORDER.index(detail.status)
                        if detail.status in CRM_STAGE_ORDER
                        else 0
                    )
                    new_stage = st.selectbox(
                        "Current Status",
                        options=CRM_STAGE_ORDER,
                        index=idx,
                        format_func=lambda s: CRM_STAGE_LABELS.get(s, s),
                    )
                    note = st.text_input("Note (optional)")
                    if st.button("Update Status", type="primary"):
                        lead_service.update_lead_status(lead_id, new_stage, note)  # type: ignore[arg-type]
                        st.success(f"Status updated to {CRM_STAGE_LABELS[new_stage]}.")
                        st.rerun()

                with right:
                    st.markdown("**Lead Details**")
                    if detail.enrichments:
                        enr_df = pd.DataFrame(
                            [
                                {
                                    "Field": e.field_name.replace("_", " ").title(),
                                    "Value": e.enriched_value,
                                    "Type": e.verification_status.title(),
                                }
                                for e in detail.enrichments
                            ]
                        )
                        st.dataframe(enr_df, use_container_width=True, hide_index=True, height=200)

                    st.markdown("**CRM Sync**")
                    b1, b2 = st.columns(2)
                    if b1.button("Sync to Google Sheets"):
                        res = crm_service.sync_to_google_sheets(lead_id)
                        if res.sync_status == "synced":
                            st.success("Synced to Google Sheets.")
                        else:
                            st.warning("Connect Google Sheets credentials to enable syncing.")
                    if b2.button("Sync to HubSpot"):
                        res = crm_service.sync_to_hubspot(lead_id)
                        if res.sync_status == "synced":
                            st.success("Synced to HubSpot.")
                        else:
                            st.info("Connect HubSpot credentials to enable optional syncing.")

                    st.markdown("**Automation Activity**")
                    activities = crm_service.get_lead_activities(lead_id)
                    if not activities:
                        st.caption("No activity recorded yet.")
                    else:
                        for act in activities[:6]:
                            label = act.activity_type.replace("_", " ").title()
                            st.caption(f"{act.occurred_at[:19].replace('T', ' ')} — **{label}**")

    # -------------------------------------------------------------------------
    # 5. AI EMAIL ASSISTANT
    # -------------------------------------------------------------------------
    elif section == "AI Email Assistant":
        st.caption(
            "Review, edit, and approve outreach drafts before sending. Emails are never sent automatically."
        )
        drafts = personalization_service.list_drafts(limit=200)
        leads_map = {r["lead_id"]: r for r in data["leads"]}

        visible_drafts = [d for d in drafts if d.lead_id in leads_map]
        if not visible_drafts:
            st.info("Your outreach drafts will appear here once generated.")
        else:
            draft_options = {
                f"{leads_map[d.lead_id]['first_name']} {leads_map[d.lead_id]['last_name']} "
                f"({leads_map[d.lead_id]['company_name']}) — {d.approval_status.replace('_', ' ').title()}": d
                for d in visible_drafts
            }
            chosen_key = st.selectbox("Select Draft", list(draft_options.keys()))
            draft = draft_options[chosen_key]
            prospect = leads_map[draft.lead_id]

            col_info, col_editor = st.columns([1, 1.6])
            with col_info:
                st.markdown("#### Prospect Information")
                st.write(
                    f"**Name:** {prospect['first_name']} {prospect['last_name']}  \n"
                    f"**Company:** {prospect['company_name']}  \n"
                    f"**Job Title:** {prospect.get('job_title') or '—'}  \n"
                    f"**Industry:** {prospect.get('industry') or '—'}  \n"
                    f"**Lead Fit Score:** {prospect.get('current_score')}/100 "
                    f"({prospect.get('qualification_category') or 'Unqualified'})  \n"
                    f"**Approval Status:** {draft.approval_status.replace('_', ' ').title()}"
                )
                st.markdown("#### Qualification Reason")
                st.info(prospect.get("score_explanation") or "No score explanation available.")

            with col_editor:
                st.markdown("#### Review & Edit Email Draft")
                edited_subject = st.text_input("Subject Line", value=draft.subject_line)
                edited_body = st.text_area("Email Draft", value=draft.full_email_body, height=260)
                reviewer = st.text_input("Reviewed By", value=draft.approved_by or "Growth Team")

                a1, a2, a3 = st.columns(3)
                if a1.button("Save Edits"):
                    personalization_service.edit_draft_content(
                        draft.draft_id,
                        subject_line=edited_subject,
                        full_email_body=edited_body,
                    )
                    st.success("Draft edits saved.")
                    st.rerun()
                if a2.button("Approve Draft", type="primary"):
                    personalization_service.edit_draft_content(
                        draft.draft_id,
                        subject_line=edited_subject,
                        full_email_body=edited_body,
                    )
                    personalization_service.review_draft(
                        draft.draft_id,
                        approval_status="approved",
                        reviewer=reviewer,
                    )
                    st.success("Draft approved and ready for manual outreach.")
                    st.rerun()
                if a3.button("Reject Draft"):
                    personalization_service.review_draft(
                        draft.draft_id,
                        approval_status="rejected",
                        reviewer=reviewer,
                    )
                    st.warning("Draft rejected.")
                    st.rerun()


if __name__ == "__main__":
    main()
