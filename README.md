# GrowthPilot AI

## Project Introduction

GrowthPilot AI is a B2B lead management, scoring, and outreach preparation tool I built to explore how SaaS growth teams qualify inbound leads. Most B2B teams collect prospects from web forms, ads, webinars, and CSV imports, but those lists often arrive messy, duplicated, and hard to prioritize. I built this project to connect lead cleaning, transparent rule-based scoring, AI-assisted email drafting, and pipeline tracking into one working application.

## What It Does

- Imports leads from CSV files or via FastAPI endpoints, checks required fields and email formats, standardizes common fields (job titles, company names, industries, countries), blocks duplicate emails, and logs rejected rows.
- Enriches lead records with rule-based industry categories, company size bands, decision-maker classifications, and missing-field checks while keeping verified inputs separate from inferred values.
- Scores each lead on a configurable 100-point Ideal Customer Profile (ICP) model (`High Fit`, `Medium Fit`, `Low Fit`) and stores a plain-English explanation for every score.
- Uses the OpenAI API to draft concise, 5-part outreach emails, checks the response for clichés or unsupported claims before saving, and requires human review and approval before any email is used.
- Includes an importable n8n workflow (`workflows/lead_automation.json`) for webhook intake, duplicate checks, retries, Google Sheets logging, Slack alerts for high-fit leads, and execution logging.
- Syncs lead records to Google Sheets (primary) or HubSpot (optional) through their official REST APIs when credentials are provided.
- Provides a Streamlit and Plotly dashboard to view growth metrics, filter and update leads across 9 CRM stages, review activity history, and edit or approve AI email drafts.

## How It Works

1. **Lead Intake**: Leads enter through a CSV upload (`POST /api/v1/leads/import`), a single-lead API call (`POST /api/v1/leads`), or the n8n webhook workflow.
2. **Validation & Deduplication**: Missing required fields, invalid emails, and duplicate addresses are rejected and saved to the `rejected_leads` table instead of polluting the main list.
3. **Lead Details & Scoring**: Valid leads are classified by industry, company size, and decision-maker role, then scored from 0 to 100 using weights defined in `app/scoring/scoring_config.json`.
4. **AI Email Assistant**: For a scored lead, `POST /api/v1/personalization/generate` builds a prompt from stored lead context, calls OpenAI, validates the JSON output, and saves the draft with `pending_review` status.
5. **Review & Tracking**: In the Streamlit dashboard, a team member can filter leads, update statuses (from `New` through `Meeting Booked` or `Disqualified`), edit and approve or reject drafts, sync records to Google Sheets or HubSpot, and monitor funnel metrics.

## Dashboard Preview

Screenshots have not been added to the repository yet. Once you run the Streamlit app locally (`streamlit run app/dashboard/app.py`), you can explore five views:

- **Overview**: Total leads, qualified leads, high-fit leads, average score, meetings booked, and qualification rate.
- **Lead Performance**: Leads by source, industry breakdown, qualification rates by channel, score distribution, and decision-maker mix.
- **Lead Journey**: Stage progression from new leads through outreach drafted, contacted, and meetings booked.
- **Lead Management**: Search, filters, lead details, status updates, CRM sync buttons, and activity history.
- **AI Email Assistant**: Prospect details, score explanation, editable subject line and email body, and Approve/Reject controls.

## Tech Stack

- **Python & FastAPI**: REST API, request validation (Pydantic), and backend services.
- **SQLite & SQL**: Local relational database using a standard schema (`database/schema.sql`) designed to be portable to PostgreSQL.
- **OpenAI Python SDK**: Generates structured outreach email drafts when `OPENAI_API_KEY` is configured.
- **n8n**: Workflow automation definition (`workflows/lead_automation.json`) for webhook-driven lead processing.
- **Google Sheets API v4 & HubSpot API v3**: Optional CRM sync connectors using `httpx`.
- **Streamlit, Plotly & Pandas**: Interactive dashboard, charts, and CRM review UI.
- **Pytest**: Unit, integration, and regression test suite.

## Project Structure

```text
Growthpilot-ai/
├── app/
│   ├── api/                # FastAPI routers (leads, personalization, crm, workflows)
│   ├── crm/                # Google Sheets and optional HubSpot sync clients
│   ├── dashboard/          # Streamlit app and Plotly chart builders
│   ├── personalization/    # OpenAI client, prompt builder, validator, approval service
│   ├── scoring/            # Configurable 100-point ICP scoring engine and JSON rules
│   ├── services/           # Lead capture, enrichment, and analytics services
│   ├── config.py
│   ├── database.py
│   ├── main.py
│   └── models.py
├── data/
│   ├── generate_synthetic_leads.py
│   └── synthetic_leads.csv # 550 synthetic B2B leads for local testing and demos
├── database/
│   └── schema.sql
├── tests/                  # Pytest test suites
├── workflows/
│   └── lead_automation.json
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── LICENSE
├── README.md
└── requirements.txt
```

## Getting Started

1. **Clone the repository**
   ```bash
   git clone https://github.com/PrinceNsut27/Growthpilot-ai.git
   cd Growthpilot-ai
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows (PowerShell)
   .\.venv\Scripts\Activate.ps1
   # macOS / Linux
   source .venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   ```bash
   # Windows (PowerShell)
   Copy-Item .env.example .env
   # macOS / Linux
   cp .env.example .env
   ```

5. **Initialize the database and load the synthetic dataset**
   ```bash
   python -c "from app.database import DatabaseManager; from app.services.lead_service import LeadService; from app.services.enrichment_service import EnrichmentService; from app.scoring.icp_scoring import ICPScoringEngine; db = DatabaseManager(); db.init_db(); s, ids = LeadService(db).import_csv_file('data/synthetic_leads.csv'); EnrichmentService(db).enrich_all(ids); ICPScoringEngine(db).score_all(ids); print(s)"
   ```

6. **Run the FastAPI backend** (API docs at `http://127.0.0.1:8000/docs`)
   ```bash
   uvicorn app.main:app --reload
   ```

7. **Run the Streamlit dashboard** (opens at `http://localhost:8501`)
   ```bash
   streamlit run app/dashboard/app.py
   ```

8. **Run the test suite**
   ```bash
   pytest -v
   ```

## Environment Variables

Copy `.env.example` to `.env` and fill in values as needed. Never commit `.env` to Git.

- `OPENAI_API_KEY`: Required only for live AI draft generation via OpenAI.
- `OPENAI_MODEL`: OpenAI model name (defaults to `gpt-4o-mini`).
- `OPENAI_BASE_URL`: OpenAI API base URL (defaults to `https://api.openai.com/v1`).
- `OPENAI_TIMEOUT_SECONDS`: Timeout in seconds for OpenAI requests (defaults to `30`).
- `GROWTHPILOT_DB_PATH`: Path to the SQLite database file (defaults to `data/growthpilot.db`).
- `GROWTHPILOT_API_KEY`: Optional internal key; when set, `/api/*` routes require an `X-API-Key` header.
- `GOOGLE_SHEETS_SPREADSHEET_ID`: Target Google Sheet ID for CRM sync.
- `GOOGLE_SHEETS_SHEET_NAME`: Target sheet tab name (defaults to `Qualified_Leads_and_Drafts`).
- `GOOGLE_SHEETS_ACCESS_TOKEN`: OAuth2 access token for Google Sheets API v4.
- `HUBSPOT_ACCESS_TOKEN`: Optional HubSpot Private App token for Contacts API v3 sync.

## Limitations

- **Synthetic data only**: The included dataset (`data/synthetic_leads.csv`) is completely synthetic. Real B2B deployments would need proper GDPR, CCPA, and CAN-SPAM consent tracking.
- **External services need setup**: Live OpenAI generation, Google Sheets sync, HubSpot sync, and running `workflows/lead_automation.json` inside an n8n instance require valid credentials and have not been executed against live external accounts in this repository.
- **Rule-based enrichment**: Enrichment classifies submitted data and extracts corporate email domains using internal rules rather than calling third-party enrichment APIs.
- **No automatic email sending**: Outreach drafts stop at human approval by design; email dispatch is not wired up.
- **Local SQLite database**: SQLite works well for local development and testing, but multi-user deployments should use PostgreSQL.

## What's Next

- Migrate database storage from SQLite to PostgreSQL with schema migrations.
- Add dashboard screenshots captured from a live local session.
- Connect an authorized third-party enrichment API with clear source attribution.
- Calibrate ICP scoring weights using historical meeting and closed-won deal data.
- Add an opt-in, compliance-checked email sending step triggered only after human approval.
