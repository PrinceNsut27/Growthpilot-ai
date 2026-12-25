"""FastAPI application entrypoint for GrowthPilot AI."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.crm import router as crm_router
from app.api.leads import router as leads_router
from app.api.personalization import router as personalization_router
from app.api.workflows import router as workflows_router
from app.config import configure_logging, get_internal_api_key
from app.database import DatabaseManager
from app.personalization.openai_client import LLMClientProtocol

logger = logging.getLogger(__name__)


def create_app(
    db_path: Path | str | None = None,
    llm_client: LLMClientProtocol | None = None,
) -> FastAPI:
    """Create and configure the GrowthPilot AI FastAPI application."""
    configure_logging()
    app = FastAPI(
        title="GrowthPilot AI — B2B Growth & Lead Intelligence API",
        version="0.3.0",
        description=(
            "Lead Management, Enrichment, Transparent 100-Point ICP Scoring, "
            "AI Outreach Personalization, and n8n Workflow Logging API."
        ),
    )

    db = DatabaseManager(db_path=db_path)
    db.init_db()
    app.state.db = db
    app.state.llm_client = llm_client

    @app.middleware("http")
    async def api_key_guard(request: Request, call_next):
        expected_key = get_internal_api_key()
        if expected_key and request.url.path.startswith("/api/"):
            provided_key = request.headers.get("X-API-Key")
            if provided_key != expected_key:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or missing X-API-Key header."},
                )
        return await call_next(request)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s %s: %s", request.method, request.url.path, exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error. Check server logs for details."},
        )

    @app.get("/health", tags=["System"])
    def health_check() -> dict[str, str]:
        return {"status": "ok", "service": "GrowthPilot AI"}

    app.include_router(leads_router)
    app.include_router(personalization_router)
    app.include_router(workflows_router)
    app.include_router(crm_router)
    return app


app = create_app()
