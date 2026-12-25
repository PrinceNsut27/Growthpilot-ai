"""Prompt rendering for AI Email Assistant outreach drafts."""

from __future__ import annotations

from typing import Any

PROMPT_VERSION = "v1.0"

OUTREACH_PROMPT_TEMPLATE = """You are a B2B demand generation specialist writing a concise, natural outreach email draft on behalf of FlowPilot Software (a workflow automation platform for mid-sized businesses).

STRICT RULES:
1. Keep the entire email concise (under 140 words total), clear, and conversational.
2. Avoid generic sales clichés (do NOT use phrases like "I hope this email finds you well", "just checking in", "game-changer", "revolutionary", "guaranteed", "synergy", or "award-winning").
3. NEVER invent company achievements, funding rounds, recent news, customer names, or unverified prospect details.
4. NEVER make unsupported numerical claims (e.g. do NOT claim "10x ROI", "save 50% time", or "guaranteed results").
5. Ground every sentence strictly in the lead context provided below.
6. Return ONLY a valid JSON object with these exact five string keys:
   - "subject_line"
   - "personalized_opening"
   - "relevant_business_problem"
   - "value_proposition"
   - "call_to_action"

PROSPECT CONTEXT:
- Prospect Name: {prospect_name}
- Job Title: {job_title}
- Decision-Maker Category: {decision_maker_category}
- Company Name: {company_name}
- Company Industry: {industry}
- Company Size: {company_size}
- Country: {country}
- Lead Source: {lead_source}
- Stated Business Use Case / Notes: {use_case_notes}
- Lead Fit Score: {icp_score}/100 ({qualification_category})
- Qualification Explanation: {qualification_explanation}

OUTPUT FORMAT (JSON ONLY):
{{
  "subject_line": "Short, specific subject line (<= 70 characters)",
  "personalized_opening": "1-2 natural sentences referencing their role/context without flattery or fabricated facts.",
  "relevant_business_problem": "1-2 sentences articulating a realistic operational workflow bottleneck for their role and company size.",
  "value_proposition": "1-2 sentences explaining how workflow automation addresses that bottleneck without unsupported claims.",
  "call_to_action": "1 polite, low-friction next step (e.g., a brief 15-minute walkthrough)."
}}
"""


def build_outreach_prompt(lead: dict[str, Any]) -> str:
    """Render the outreach prompt strictly from verified/inferred lead context."""
    first_name = (lead.get("first_name") or "").strip()
    last_name = (lead.get("last_name") or "").strip()
    prospect_name = f"{first_name} {last_name}".strip() or "there"

    employee_count = lead.get("employee_count")
    size_band = lead.get("company_size_band") or "Unknown"
    if employee_count is not None:
        company_size = f"{employee_count} employees ({size_band})"
    else:
        company_size = size_band

    use_case_notes = (lead.get("use_case_notes") or "").strip() or (
        "Not explicitly stated; focus only on general operational workflows relevant to their role."
    )

    return OUTREACH_PROMPT_TEMPLATE.format(
        prospect_name=prospect_name,
        job_title=lead.get("job_title") or "Unknown role",
        decision_maker_category=lead.get("decision_maker_category") or "Unknown",
        company_name=lead.get("company_name") or "their organization",
        industry=lead.get("industry") or "Unknown industry",
        company_size=company_size,
        country=lead.get("country") or "Unknown",
        lead_source=lead.get("lead_source") or "Unknown",
        use_case_notes=use_case_notes,
        icp_score=lead.get("current_score") if lead.get("current_score") is not None else "Not scored",
        qualification_category=lead.get("qualification_category") or "Unqualified",
        qualification_explanation=lead.get("score_explanation") or "No score explanation recorded.",
    )
