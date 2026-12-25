"""GrowthPilot AI — Clean B2B Growth & Lead Intelligence SaaS Dashboard.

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
from app.services.analytics_service import AnalyticsFilter, AnalyticsService  # noqa: E402
from app.services.lead_service import LeadService  # noqa: E402

SAAS_CSS = """
<style>
    .stApp { background-color: #F8FAFC; color: #0F172A; }
    section[data-testid="stSidebar"] { background-color: #FFFFFF; border-right: 1px solid #E2E8F0; }
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 14px 18px;
    }
    div[data-testid="stMetricLabel"] { color: #475569; font-size: 0.85rem; font-weight: 500; }
    div[data-testid="stMetricValue"] { color: #0F172A; font-size: 1.6rem; font-weight: 600; }
    .gp-header { font-size: 1.65rem; font-weight: 600; color: #0F172A; margin-bottom: 2px; }
    .gp-subtitle { font-size: 0.92rem; color: #64748B; margin-bottom: 16px; }
    .gp-badge {
        display: inline-block;
        padding: 2px 10px;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 500;
        background-color: #EFF6FF;
        color: #1D4ED8;
        border: 1px solid #BFDBFE;
        margin-bottom: 12px;
    }
</style>
"""


def fmt_pct(value: float | None) -> str:
    return f"{value:.1f}%" if value is not None else "N/A"


def fmt_score(value: float | None) -> str:
    return f"{value:.1f} / 100" if value is not None else "N/A"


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
    st.sidebar.markdown("**Filters**")
    opts = analytics.get_filter_options()
    use_date_filter = st.sidebar.checkbox("Filter by date", value=False)
    date_from = None
    date_to = None
    if use_date_filter:
        c1, c2 = st.sidebar.columns(2)
        date_from = c1.date_input("From").isoformat()
        date_to = c2.date_input("To").isoformat()

    selected_industries = st.sidebar.multiselect("Industry", opts["industries"])
    selected_countries = st.sidebar.multiselect("Country", opts["countries"])
    selected_sources = st.sidebar.multiselect("Acquisition Source", opts["lead_sources"])
    selected_categories = st.sidebar.multiselect("Lead Category", opts["qualification_categories"])

    flt = AnalyticsFilter(
        date_from=date_from,
        date_to=date_to,
        industries=selected_industries or None,
        countries=selected_countries or None,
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
            '<span class="gp-badge">Demo Dataset: Synthetic B2B Leads</span>',
            unsafe_allow_html=True,
        )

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
            st.info("No leads match the current search and filters.")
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
                            st.warning(res.error_message or "Google Sheets is not configured.")
                    if b2.button("Sync to HubSpot"):
                        res = crm_service.sync_to_hubspot(lead_id)
                        if res.sync_status == "synced":
                            st.success("Synced to HubSpot.")
                        else:
                            st.info(res.error_message or "HubSpot is optional and not configured.")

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
            "Review, edit, and approve personalized outreach drafts. Emails are never sent automatically."
        )
        drafts = personalization_service.list_drafts(limit=200)
        leads_map = {r["lead_id"]: r for r in data["leads"]}

        visible_drafts = [d for d in drafts if d.lead_id in leads_map]
        if not visible_drafts:
            st.info(
                "No outreach drafts available yet for the selected leads. "
                "Generate drafts via the API or automation workflow to review and approve them here."
            )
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
                st.info(prospect.get("score_explanation") or "No score explanation recorded.")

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
