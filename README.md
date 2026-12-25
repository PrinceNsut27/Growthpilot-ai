# GrowthPilot AI

**B2B Growth & Lead Intelligence Platform** for mid-market SaaS growth teams.

> **Synthetic Data Notice**: All sample prospects and companies in `data/synthetic_leads.csv` are 100% synthetic (`is_synthetic = true`). No real company or personal data is included.

---

## 1. Project Overview
GrowthPilot AI centralizes B2B lead capture, validation, deduplication, transparent lead enrichment, configurable 100-point lead fit scoring, AI-assisted outreach drafting (with mandatory human approval), n8n workflow automation, CRM synchronization, and growth analytics in one clean Python application.

---

## 2. Business Problem
B2B SaaS growth teams collect leads from website forms, paid ads, webinars, content downloads, and outbound lists, but struggle with:
- **Messy, duplicated records** caused by inconsistent formatting and missing fields.
- **Unclear prioritization**, leaving sales teams unsure which leads match the Ideal Customer Profile (ICP).
- **Repetitive outreach preparation**, while unguarded AI tools risk generic sales clichés or unsupported claims.
- **Disconnected funnel reporting**, making it difficult to evaluate channel quality or track progression to booked meetings.

---

## 3. Main Features
- **Lead Capture & Hygiene (`app/services/lead_service.py`)**: FastAPI endpoints and CSV batch import with mandatory field validation, email format checks, title/company/industry/country standardization, case-insensitive duplicate blocking, and a `rejected_leads` audit log.
- **Lead Details & Provenance (`app/services/enrichment_service.py`)**: Categorizes industries, groups company sizes, classifies decision-maker roles, flags missing fields, and clearly separates **verified** inputs from **inferred** classifications.
- **Configurable Lead Fit Score (`app/scoring/icp_scoring.py`)**: Transparent 100-point scoring rubric (`app/scoring/scoring_config.json`) across Industry (25), Company Size (20), Job Role (25), Geography (10), and Business Use Case (20) with `High Fit` (80–100), `Medium Fit` (60–79), and `Low Fit` (<60) tiers and plain-English explanations.
- **AI Email Assistant (`app/personalization/`)**: OpenAI API integration generating concise 5-part outreach drafts, strictly validated against generic clichés and unsupported claims before storage, with editing and mandatory human approval (`pending_review` → `approved` / `rejected`). Emails are never sent automatically.
- **n8n Automation (`workflows/lead_automation.json`)**: Importable webhook workflow covering validation, duplicate checks, backend ingestion/scoring, AI draft generation, Google Sheets logging, Slack High-Fit alerts, retries, and execution logging.
- **CRM Sync (`app/crm/`)**: Google Sheets REST API v4 (primary) and HubSpot Contacts API v3 (optional), with full activity history and sync logs.
- **SaaS Growth Dashboard (`app/dashboard/`)**: Minimal Streamlit + Plotly workspace with 5 business-focused views and zero-denominator-safe KPIs.

---

## 4. Dashboard Preview
Launch the Streamlit workspace (`streamlit run app/dashboard/app.py`) to explore five clean sections:
- **Overview**: Total Leads, Qualified Leads, High-Fit Leads, Average Lead Score, Meetings Booked, and Lead Qualification Rate.
- **Lead Performance**: Leads by source, industry-wise distribution, qualification by acquisition source, lead category distribution, and decision-maker mix.
- **Lead Journey**: Stage progression from New Leads → Enriched → Qualified → Outreach Drafted → Contacted → Meetings Booked.
- **Lead Management**: Search, filters, lead profile details, 9-stage status updates, CRM sync, and automation activity history.
- **AI Email Assistant**: Prospect summary, qualification reason, editable subject line & email draft, and Approve / Reject controls.

---

## 5. Technology Stack
- **Backend**: Python 3.11+, FastAPI, Pydantic v2, Uvicorn
- **Database**: SQLite (zero-config local) with standard relational SQL schema portable to PostgreSQL (`database/schema.sql`)
- **AI Integration**: OpenAI Python SDK (`gpt-4o-mini`, configurable via environment variables)
- **Workflow Automation**: n8n (`workflows/lead_automation.json`)
- **CRM**: Google Sheets API v4 (primary), HubSpot API v3 (optional)
- **Dashboard & Analytics**: Streamlit, Plotly, Pandas
- **Testing**: Pytest, FastAPI `TestClient`, HTTPX

---

## 6. Architecture Overview

```mermaid
flowchart LR
    Sources["CSV Lists / Webhooks (n8n)"] --> API["FastAPI Backend"]
    API --> Hygiene["Validation, Standardization & Deduplication"]
    Hygiene --> DB[("SQLite / PostgreSQL")]
    DB --> Enrich["Lead Details (Verified vs. Inferred)"] --> DB
    DB --> Score["Lead Fit Score (Configurable 100-pt Model)"] --> DB
    DB --> AI["AI Email Assistant (OpenAI + Validator + Approval)"] --> DB
    DB --> CRM["Google Sheets / Optional HubSpot"]
    DB --> UI["Streamlit + Plotly SaaS Dashboard"]
```

---

## Quick Start & Testing

### 1. Local Setup
```bash
python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

### 2. Seed Synthetic Demo Data
```bash
python -c "from app.database import DatabaseManager; from app.services.lead_service import LeadService; from app.services.enrichment_service import EnrichmentService; from app.scoring.icp_scoring import ICPScoringEngine; db = DatabaseManager(); db.init_db(); s, ids = LeadService(db).import_csv_file('data/synthetic_leads.csv'); EnrichmentService(db).enrich_all(ids); ICPScoringEngine(db).score_all(ids); print(s)"
```

### 3. Run FastAPI & Streamlit Dashboard
```bash
# Terminal 1 — FastAPI (Swagger UI at http://127.0.0.1:8000/docs)
uvicorn app.main:app --reload

# Terminal 2 — Streamlit Dashboard (http://localhost:8501)
streamlit run app/dashboard/app.py
```

### 4. Run Automated Tests
```bash
pytest -v
```

### 5. Optional Docker Compose
```bash
docker compose up --build
```

---

## Limitations & Verification Scope
- **Local Automated Verification**: Lead capture, deduplication, enrichment, 100-point scoring, AI draft validation/editing/approval, CRM sync guardrails, analytics KPIs, and Plotly chart rendering are verified via `pytest`.
- **External Integrations**: Live calls to OpenAI, Google Sheets, HubSpot, and live execution inside an n8n server require valid credentials in `.env` and an active n8n instance importing `workflows/lead_automation.json`.
- **Privacy**: Only synthetic data is included; production deployments handling real B2B contacts require GDPR/CCPA/CAN-SPAM consent tracking and managed PostgreSQL security controls.

---

## License
MIT — see [LICENSE](LICENSE).
