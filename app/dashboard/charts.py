"""Minimal, clear Plotly chart builders for the GrowthPilot AI SaaS dashboard."""

from __future__ import annotations

from typing import Any

import pandas as pd
import plotly.graph_objects as go

COLOR_PRIMARY = "#2563EB"
COLOR_HIGH_FIT = "#059669"
COLOR_MEDIUM_FIT = "#D97706"
COLOR_LOW_FIT = "#DC2626"
COLOR_MUTED = "#64748B"
GRID_COLOR = "#E2E8F0"
TEXT_COLOR = "#0F172A"

BASE_LAYOUT: dict[str, Any] = {
    "template": "plotly_white",
    "paper_bgcolor": "#FFFFFF",
    "plot_bgcolor": "#FFFFFF",
    "font": {"family": "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif", "color": TEXT_COLOR, "size": 12},
    "margin": {"l": 20, "r": 20, "t": 48, "b": 20},
    "legend": {"orientation": "h", "yanchor": "bottom", "y": 1.02, "xanchor": "right", "x": 1},
}


def _empty_figure(title: str, message: str = "No data available for current filters.") -> go.Figure:
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        x=0.5,
        y=0.5,
        xref="paper",
        yref="paper",
        showarrow=False,
        font={"size": 13, "color": COLOR_MUTED},
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15, "color": TEXT_COLOR}},
        xaxis={"visible": False},
        yaxis={"visible": False},
        height=320,
        **BASE_LAYOUT,
    )
    return fig


def build_source_comparison_chart(source_perf: list[dict[str, Any]]) -> go.Figure:
    """Leads by acquisition source (Total vs. High-Fit)."""
    title = "Leads by Source"
    if not source_perf:
        return _empty_figure(title)
    df = pd.DataFrame(source_perf)
    fig = go.Figure(
        data=[
            go.Bar(name="Total Leads", x=df["lead_source"], y=df["total_leads"], marker_color=COLOR_PRIMARY),
            go.Bar(name="High-Fit Leads", x=df["lead_source"], y=df["high_fit_leads"], marker_color=COLOR_HIGH_FIT),
        ]
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        barmode="group",
        xaxis_title="",
        yaxis_title="Leads",
        yaxis={"rangemode": "tozero", "gridcolor": GRID_COLOR},
        height=340,
        **BASE_LAYOUT,
    )
    return fig


def build_qualification_funnel_chart(funnel_data: list[dict[str, Any]]) -> go.Figure:
    """Lead Journey funnel across core pipeline stages."""
    title = "Lead Journey"
    if not funnel_data or funnel_data[0]["count"] == 0:
        return _empty_figure(title)
    stage_rename = {"Captured": "New Leads", "Meeting Booked": "Meetings Booked"}
    ordered_keep = [
        "Captured",
        "Enriched",
        "Qualified",
        "Outreach Drafted",
        "Contacted",
        "Meeting Booked",
    ]
    rows = [
        {"stage": stage_rename.get(r["stage"], r["stage"]), "count": r["count"]}
        for r in funnel_data
        if r["stage"] in ordered_keep
    ]
    df = pd.DataFrame(rows)
    fig = go.Figure(
        go.Funnel(
            y=df["stage"],
            x=df["count"],
            textinfo="value+percent initial",
            marker={"color": COLOR_PRIMARY},
        )
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        height=360,
        **BASE_LAYOUT,
    )
    return fig


def build_icp_score_distribution_chart(score_values: list[int]) -> go.Figure:
    """Lead Fit Score distribution (0–100)."""
    title = "Lead Fit Score Distribution"
    if not score_values:
        return _empty_figure(title, "No scored leads in current selection.")
    fig = go.Figure(
        go.Histogram(
            x=score_values,
            xbins={"start": 0, "end": 105, "size": 5},
            marker_color=COLOR_PRIMARY,
            opacity=0.85,
        )
    )
    fig.add_vline(x=60, line_dash="dash", line_color=COLOR_MEDIUM_FIT, annotation_text="Medium (60)")
    fig.add_vline(x=80, line_dash="dash", line_color=COLOR_HIGH_FIT, annotation_text="High Fit (80)")
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        xaxis_title="Lead Fit Score",
        yaxis_title="Leads",
        xaxis={"range": [0, 102]},
        yaxis={"rangemode": "tozero", "gridcolor": GRID_COLOR},
        height=340,
        **BASE_LAYOUT,
    )
    return fig


def build_industry_qualification_chart(industry_dist: list[dict[str, Any]]) -> go.Figure:
    """Industry-wise lead distribution by category."""
    title = "Industry-Wise Distribution"
    if not industry_dist:
        return _empty_figure(title)
    df = pd.DataFrame(industry_dist)
    fig = go.Figure(
        data=[
            go.Bar(name="High Fit", x=df["industry"], y=df["high_fit"], marker_color=COLOR_HIGH_FIT),
            go.Bar(name="Medium Fit", x=df["industry"], y=df["medium_fit"], marker_color=COLOR_MEDIUM_FIT),
            go.Bar(name="Low Fit", x=df["industry"], y=df["low_fit"], marker_color=COLOR_LOW_FIT),
        ]
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        barmode="stack",
        xaxis_title="",
        yaxis_title="Leads",
        yaxis={"rangemode": "tozero", "gridcolor": GRID_COLOR},
        height=340,
        **BASE_LAYOUT,
    )
    return fig


def build_status_breakdown_chart(status_breakdown: list[dict[str, Any]]) -> go.Figure:
    """Current lead status counts across CRM stages."""
    title = "Leads by Current Status"
    if not status_breakdown or sum(r["count"] for r in status_breakdown) == 0:
        return _empty_figure(title)
    df = pd.DataFrame(status_breakdown)
    fig = go.Figure(
        go.Bar(
            x=df["status_label"],
            y=df["count"],
            marker_color=COLOR_PRIMARY,
            text=df["count"],
            textposition="outside",
        )
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        xaxis_title="",
        yaxis_title="Leads",
        yaxis={"rangemode": "tozero", "gridcolor": GRID_COLOR},
        height=340,
        **BASE_LAYOUT,
    )
    return fig


def build_conversion_by_source_chart(source_perf: list[dict[str, Any]]) -> go.Figure:
    """Qualification and High-Fit rates by acquisition source (%)."""
    title = "Qualification by Acquisition Source (%)"
    if not source_perf:
        return _empty_figure(title)
    df = pd.DataFrame(source_perf)
    fig = go.Figure(
        data=[
            go.Bar(
                name="Qualification Rate (%)",
                x=df["lead_source"],
                y=df["qualification_rate"].fillna(0),
                marker_color=COLOR_PRIMARY,
            ),
            go.Bar(
                name="High-Fit Share (%)",
                x=df["lead_source"],
                y=df["high_fit_rate"].fillna(0),
                marker_color=COLOR_HIGH_FIT,
            ),
        ]
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        barmode="group",
        xaxis_title="",
        yaxis_title="Rate (%)",
        yaxis={"range": [0, 108], "gridcolor": GRID_COLOR},
        height=340,
        **BASE_LAYOUT,
    )
    return fig


def build_high_vs_low_fit_chart(fit_comparison: list[dict[str, Any]]) -> go.Figure:
    """Lead category distribution (High Fit, Medium Fit, Low Fit)."""
    title = "Lead Category Distribution"
    if not fit_comparison or sum(r["count"] for r in fit_comparison) == 0:
        return _empty_figure(title, "No qualified leads in current selection.")
    df = pd.DataFrame(fit_comparison)
    colors = {
        "High Fit": COLOR_HIGH_FIT,
        "Medium Fit": COLOR_MEDIUM_FIT,
        "Low Fit": COLOR_LOW_FIT,
    }
    fig = go.Figure(
        go.Bar(
            x=df["category"],
            y=df["count"],
            marker_color=[colors.get(c, COLOR_MUTED) for c in df["category"]],
            text=df["count"],
            textposition="outside",
        )
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        xaxis_title="",
        yaxis_title="Leads",
        yaxis={"rangemode": "tozero", "gridcolor": GRID_COLOR},
        height=340,
        **BASE_LAYOUT,
    )
    return fig


def build_decision_maker_chart(dm_dist: list[dict[str, Any]]) -> go.Figure:
    """Decision-maker role mix."""
    title = "Decision-Maker Mix"
    if not dm_dist:
        return _empty_figure(title)
    df = pd.DataFrame(dm_dist)
    fig = go.Figure(
        go.Bar(
            y=df["decision_maker_category"],
            x=df["count"],
            orientation="h",
            marker_color=COLOR_PRIMARY,
            text=df["count"],
            textposition="outside",
        )
    )
    fig.update_layout(
        title={"text": title, "font": {"size": 15}},
        xaxis_title="Leads",
        yaxis_title="",
        xaxis={"rangemode": "tozero", "gridcolor": GRID_COLOR},
        yaxis={"autorange": "reversed"},
        height=340,
        **BASE_LAYOUT,
    )
    return fig
