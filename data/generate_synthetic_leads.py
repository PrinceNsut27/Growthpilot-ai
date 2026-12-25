"""Generate a reproducible synthetic B2B lead dataset for GrowthPilot AI.

All generated records are 100% synthetic (fictional companies and contacts)
and explicitly labeled with ``is_synthetic = true``.

The generator intentionally injects realistic data quality issues:
- Missing values (~10% across email, company_name, employee_count, job_title, country)
- Exact and near-duplicate email records (~5%)
- Inconsistent formatting (country aliases, industry casing/synonyms, invalid employee counts,
  malformed emails)
"""

from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 42
TOTAL_BASE_LEADS = 520
DUPLICATE_COUNT = 30  # Total = 550 synthetic leads

FIRST_NAMES = [
    "Aarav", "Elena", "Marcus", "Priya", "Liam", "Sofia", "Noah", "Maya",
    "Daniel", "Chloe", "Rohan", "Hannah", "Lucas", "Ananya", "Ethan", "Zoe",
    "Victor", "Nadia", "Oliver", "Tessa", "Kiran", "Clara", "Julian", "Meera",
    "Samuel", "Freya", "Adrian", "Layla", "Owen", "Iris",
]

LAST_NAMES = [
    "Patel", "Kowalski", "Bennett", "Sharma", "OConnor", "Lindqvist", "Brooks", "Nair",
    "Vargas", "Mercer", "Desai", "Fletcher", "Moreau", "Iyer", "Caldwell", "Sato",
    "Richter", "Alvarez", "Sinclair", "Chen", "Kulkarni", "Bauer", "Hayes", "Reddy",
    "whitaker", "Jensen", "Foster", "Bhatia", "grayson", "Silva",
]

COMPANY_PREFIXES = [
    "Northstar", "Bluepeak", "Veloce", "Stratos", "Clearpath", "Helios", "Cinder",
    "Meridian", "Cobalt", "Apexia", "Veridian", "Pulsegrid", "Kinetix", "Oakhaven",
    "Silverline", "Bridgeway", "Ironclad", "Brightloom", "Nexora", "Corebridge",
    "Cloudspire", "Optivance", "Taskweave", "Flowcrest", "Dataharbor",
]

COMPANY_SUFFIXES = [
    "Systems", "Labs", "Solutions", "Consulting", "Technologies", "Partners",
    "Digital", "Ops", "Group", "Services", "Analytics", "Cloud", "Works",
]

INDUSTRIES_CLEAN = [
    ("SaaS", 0.24),
    ("IT Services", 0.18),
    ("Consulting", 0.16),
    ("Business Process Outsourcing", 0.14),
    ("Technology", 0.14),
    ("Financial Services", 0.05),
    ("Retail", 0.05),
    ("Hospitality", 0.04),
]

INDUSTRY_INCONSISTENT_VARIANTS = {
    "SaaS": ["saas", "SAAS", "Software as a Service", "B2B SaaS"],
    "IT Services": ["it services", "IT Consulting & Services", "Information Technology Services"],
    "Consulting": ["consulting", "Management Consulting", "Advisory"],
    "Business Process Outsourcing": ["BPO", "bpo", "Outsourcing"],
    "Technology": ["Tech", "tech", "Technology & Software"],
}

JOB_TITLES_WEIGHTED = [
    # Target ICP decision makers
    ("Head of Sales", 0.12),
    ("Sales Operations Manager", 0.12),
    ("Growth Manager", 0.12),
    ("Marketing Director", 0.12),
    ("COO", 0.10),
    ("Revenue Operations Manager", 0.12),
    # Variant titles for standardization testing
    ("Chief Operating Officer", 0.04),
    ("RevOps Manager", 0.05),
    ("VP of Sales", 0.04),
    ("Director of Marketing", 0.04),
    ("Sales Ops Lead", 0.03),
    # Non-ICP / lower authority roles
    ("Account Executive", 0.03),
    ("Customer Support Specialist", 0.03),
    ("Marketing Intern", 0.02),
    ("Operations Analyst", 0.02),
]

COUNTRIES_WEIGHTED = [
    ("United States", 0.34),
    ("United Kingdom", 0.15),
    ("Canada", 0.12),
    ("Germany", 0.10),
    ("India", 0.10),
    ("Australia", 0.08),
    ("Singapore", 0.06),
    ("Netherlands", 0.05),
]

COUNTRY_INCONSISTENT_VARIANTS = {
    "United States": ["USA", "U.S.", "us", "United States of America"],
    "United Kingdom": ["UK", "U.K.", "uk", "Britain"],
    "Germany": ["DE", "germany"],
    "Canada": ["CA", "canada"],
}

LEAD_SOURCES = [
    ("Website Demo Request", 0.22),
    ("LinkedIn Ads", 0.20),
    ("Google Search", 0.16),
    ("Webinar", 0.14),
    ("Content Download", 0.13),
    ("Partner Referral", 0.08),
    ("Outbound Campaign", 0.07),
]

USE_CASE_NOTES = [
    "Looking to automate multi-step client onboarding and CRM handoffs.",
    "Evaluating workflow automation to reduce manual sales ops reporting.",
    "Need automated approval routing across finance and operations teams.",
    "Exploring BPO ticket triage and SLA escalation workflows.",
    "Interested in syncing lead routing and HubSpot pipeline automation.",
    "Downloaded workflow automation benchmark guide for Q3 planning.",
    "Attended webinar on scaling RevOps without adding headcount.",
    "General newsletter signup; no immediate project timeline.",
    "Student researching SaaS tools for university assignment.",
    "",
]


def weighted_choice(rng: random.Random, choices: list[tuple[str, float]]) -> str:
    items, weights = zip(*choices)
    return rng.choices(items, weights=weights, k=1)[0]


def generate_employee_count(rng: random.Random) -> str:
    band = rng.choices(
        ["micro", "mid_core", "mid_upper", "enterprise"],
        weights=[0.18, 0.42, 0.25, 0.15],
        k=1,
    )[0]
    if band == "micro":
        return str(rng.randint(8, 48))
    if band == "mid_core":
        return str(rng.randint(50, 250))
    if band == "mid_upper":
        return str(rng.randint(251, 980))
    return str(rng.randint(1050, 8500))


def generate_dataset(output_path: Path) -> list[dict[str, str]]:
    rng = random.Random(SEED)
    base_time = datetime(2026, 9, 1, 9, 0, tzinfo=timezone.utc)
    rows: list[dict[str, str]] = []

    for idx in range(1, TOTAL_BASE_LEADS + 1):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        prefix = rng.choice(COMPANY_PREFIXES)
        suffix = rng.choice(COMPANY_SUFFIXES)
        company_name = f"{prefix} {suffix}"
        domain = f"{prefix.lower()}{suffix.lower()}.example.com"
        email = f"{first.lower()}.{last.lower()}{idx}@{domain}"

        industry = weighted_choice(rng, INDUSTRIES_CLEAN)
        job_title = weighted_choice(rng, JOB_TITLES_WEIGHTED)
        country = weighted_choice(rng, COUNTRIES_WEIGHTED)
        lead_source = weighted_choice(rng, LEAD_SOURCES)
        employee_count = generate_employee_count(rng)
        use_case_notes = rng.choice(USE_CASE_NOTES)
        created_at = (base_time + timedelta(hours=idx * 3, minutes=rng.randint(0, 59))).isoformat()

        # Inject controlled real-world inconsistencies (~10% of rows)
        if rng.random() < 0.08 and industry in INDUSTRY_INCONSISTENT_VARIANTS:
            industry = rng.choice(INDUSTRY_INCONSISTENT_VARIANTS[industry])
        if rng.random() < 0.08 and country in COUNTRY_INCONSISTENT_VARIANTS:
            country = rng.choice(COUNTRY_INCONSISTENT_VARIANTS[country])
        if rng.random() < 0.05:
            company_name = f"  {company_name.lower()} inc.  "
        if rng.random() < 0.05:
            job_title = f"  {job_title.lower()}  "

        # Inject controlled missing / invalid fields (~10% of rows)
        roll = rng.random()
        if roll < 0.025:
            email = ""  # Missing mandatory email
        elif roll < 0.045:
            email = f"{first.lower()}.{last.lower()}-invalid-email"  # Malformed email
        elif roll < 0.065:
            company_name = ""  # Missing mandatory company
        elif roll < 0.085:
            employee_count = ""  # Missing optional enrichment field
        elif roll < 0.10:
            employee_count = rng.choice(["-25", "unknown", "approx 200"])  # Invalid numeric format
        elif roll < 0.115:
            job_title = ""  # Missing title
        elif roll < 0.13:
            country = ""  # Missing country

        rows.append(
            {
                "external_lead_id": f"SYN-LEAD-{idx:04d}",
                "first_name": first,
                "last_name": last,
                "email": email,
                "job_title": job_title,
                "company_name": company_name,
                "company_domain": domain if company_name.strip() else "",
                "industry": industry,
                "employee_count": employee_count,
                "country": country,
                "lead_source": lead_source,
                "use_case_notes": use_case_notes,
                "created_at": created_at,
                "is_synthetic": "true",
            }
        )

    # Inject 30 exact & near-duplicate records (casing/whitespace variations)
    valid_candidates = [r for r in rows if "@" in r["email"] and r["company_name"].strip()]
    for dup_idx in range(1, DUPLICATE_COUNT + 1):
        source_row = dict(rng.choice(valid_candidates))
        source_row["external_lead_id"] = f"SYN-LEAD-DUP-{dup_idx:03d}"
        if dup_idx % 2 == 0:
            source_row["email"] = f"  {source_row['email'].upper()}  "
        source_row["created_at"] = (
            base_time + timedelta(days=90, hours=dup_idx * 2)
        ).isoformat()
        rows.append(source_row)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    return rows


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "synthetic_leads.csv"
    generated = generate_dataset(out)
    print(f"Generated {len(generated)} synthetic leads -> {out}")
