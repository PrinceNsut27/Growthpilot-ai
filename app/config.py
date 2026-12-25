"""Application configuration for GrowthPilot AI."""

from __future__ import annotations

import logging
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "growthpilot.db"
SCHEMA_PATH = BASE_DIR / "database" / "schema.sql"
SCORING_CONFIG_PATH = BASE_DIR / "app" / "scoring" / "scoring_config.json"
SYNTHETIC_CSV_PATH = BASE_DIR / "data" / "synthetic_leads.csv"


def get_db_path() -> Path:
    """Return the active SQLite database path (resolving relative env paths from project root)."""
    env_path = os.getenv("GROWTHPILOT_DB_PATH")
    if not env_path:
        return DEFAULT_DB_PATH
    if env_path == ":memory:":
        return Path(env_path)
    candidate = Path(env_path)
    return candidate if candidate.is_absolute() else (BASE_DIR / candidate)


def get_openai_api_key() -> str | None:
    """Return the OpenAI API key from environment variables (never hardcoded)."""
    return os.getenv("OPENAI_API_KEY")


def get_openai_model() -> str:
    return os.getenv("OPENAI_MODEL", "gpt-4o-mini")


def get_openai_base_url() -> str | None:
    return os.getenv("OPENAI_BASE_URL") or None


def get_openai_timeout() -> float:
    return float(os.getenv("OPENAI_TIMEOUT_SECONDS", "30"))


def get_internal_api_key() -> str | None:
    """Optional internal API key for authenticating n8n or external callers."""
    return os.getenv("GROWTHPILOT_API_KEY") or None


def configure_logging(level: int = logging.INFO) -> None:
    """Configure structured application logging."""
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
