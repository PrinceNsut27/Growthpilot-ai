"""Strict validation for AI-generated outreach drafts before database storage."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

REQUIRED_KEYS = (
    "subject_line",
    "personalized_opening",
    "relevant_business_problem",
    "value_proposition",
    "call_to_action",
)

FORBIDDEN_CLICHES = (
    "hope this email finds you well",
    "i hope this finds you well",
    "just checking in",
    "touching base",
    "game-changer",
    "game changer",
    "revolutionary",
    "award-winning",
    "synergy",
    "circle back",
)

UNSUPPORTED_CLAIM_PATTERNS = (
    (re.compile(r"\b\d+x\s*(roi|growth|faster|return|pipeline)\b", re.IGNORECASE), "unsupported multiplier claim"),
    (re.compile(r"\bguaranteed\b", re.IGNORECASE), "unsupported guarantee claim"),
    (re.compile(r"\b#1\s+(platform|solution|tool|software)\b", re.IGNORECASE), "unsupported #1 claim"),
    (re.compile(r"\b(congratulations|congrats)\s+on\s+(your\s+)?(recent\s+)?(funding|series\s+[a-d]|acquisition|ipo|award)\b", re.IGNORECASE), "fabricated company achievement"),
    (re.compile(r"\b(save|cut|reduce|increase|boost)\s+\d{1,3}%", re.IGNORECASE), "unsupported percentage claim"),
)

MAX_SUBJECT_CHARS = 90
MAX_BODY_WORDS = 180


@dataclass
class DraftValidationResult:
    is_valid: bool
    parsed: dict[str, str] = field(default_factory=dict)
    violations: list[str] = field(default_factory=list)


def validate_outreach_response(
    raw_response: str,
    *,
    allowed_source_text: str = "",
) -> DraftValidationResult:
    """Parse and validate LLM JSON output for structure, conciseness, tone, and groundedness."""
    violations: list[str] = []
    cleaned = raw_response.strip()

    # Strip accidental markdown code fences if present
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        data: Any = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        return DraftValidationResult(
            is_valid=False,
            violations=[f"Response is not valid JSON: {exc.msg}"],
        )

    if not isinstance(data, dict):
        return DraftValidationResult(
            is_valid=False,
            violations=["Response JSON must be an object with the 5 required fields."],
        )

    parsed: dict[str, str] = {}
    for key in REQUIRED_KEYS:
        val = data.get(key)
        if not isinstance(val, str) or not val.strip():
            violations.append(f"Missing or empty required field: '{key}'")
        else:
            parsed[key] = val.strip()

    if violations:
        return DraftValidationResult(is_valid=False, parsed=parsed, violations=violations)

    subject = parsed["subject_line"]
    if len(subject) > MAX_SUBJECT_CHARS:
        violations.append(
            f"Subject line too long ({len(subject)} chars; max {MAX_SUBJECT_CHARS})."
        )

    body_sections = [
        parsed["personalized_opening"],
        parsed["relevant_business_problem"],
        parsed["value_proposition"],
        parsed["call_to_action"],
    ]
    full_text = f"{subject}\n" + "\n".join(body_sections)
    word_count = len(" ".join(body_sections).split())
    if word_count > MAX_BODY_WORDS:
        violations.append(
            f"Email body too verbose ({word_count} words; max {MAX_BODY_WORDS} words)."
        )

    lower_full = full_text.lower()
    for cliche in FORBIDDEN_CLICHES:
        if cliche in lower_full:
            violations.append(f"Contains generic sales cliché: '{cliche}'")

    lower_source = allowed_source_text.lower()
    for pattern, label in UNSUPPORTED_CLAIM_PATTERNS:
        match = pattern.search(full_text)
        if match and match.group(0).lower() not in lower_source:
            violations.append(f"Contains {label}: '{match.group(0)}'")

    return DraftValidationResult(
        is_valid=len(violations) == 0,
        parsed=parsed,
        violations=violations,
    )
