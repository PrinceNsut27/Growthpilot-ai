"""OpenAI API client wrapper with retry logic and secure key management."""

from __future__ import annotations

import logging
import time
from typing import Protocol

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI, RateLimitError

from app.config import (
    get_openai_api_key,
    get_openai_base_url,
    get_openai_model,
    get_openai_timeout,
)

logger = logging.getLogger(__name__)


class LLMClientProtocol(Protocol):
    """Protocol for LLM text generation clients (allows deterministic testing)."""

    model: str

    def generate_json(self, prompt: str) -> str:
        ...


class OpenAIConfigError(RuntimeError):
    """Raised when the OpenAI API key is not configured."""


class OpenAIGenerationError(RuntimeError):
    """Raised when OpenAI API generation fails after retries."""


class OpenAIOutreachClient:
    """Calls the OpenAI Chat Completions API with exponential backoff on transient errors."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout: float | None = None,
        max_retries: int = 3,
        backoff_seconds: float = 1.0,
    ) -> None:
        self.api_key = api_key if api_key is not None else get_openai_api_key()
        self.model = model or get_openai_model()
        self.base_url = base_url if base_url is not None else get_openai_base_url()
        self.timeout = timeout if timeout is not None else get_openai_timeout()
        self.max_retries = max_retries
        self.backoff_seconds = backoff_seconds

    def _build_sdk_client(self) -> OpenAI:
        if not self.api_key or self.api_key.startswith("sk-replace-"):
            raise OpenAIConfigError(
                "OPENAI_API_KEY is not configured. Set it in your environment or .env file."
            )
        kwargs: dict[str, object] = {"api_key": self.api_key, "timeout": self.timeout}
        if self.base_url:
            kwargs["base_url"] = self.base_url
        return OpenAI(**kwargs)

    def generate_json(self, prompt: str) -> str:
        """Send prompt to OpenAI Chat Completions API requesting strict JSON output."""
        client = self._build_sdk_client()
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = client.chat.completions.create(
                    model=self.model,
                    temperature=0.3,
                    response_format={"type": "json_object"},
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are a precise B2B demand generation assistant. "
                                "Always return valid JSON matching the requested schema."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                )
                content = response.choices[0].message.content
                if not content:
                    raise OpenAIGenerationError("OpenAI returned an empty message payload.")
                return content
            except (RateLimitError, APITimeoutError, APIConnectionError) as exc:
                last_error = exc
                logger.warning(
                    "OpenAI transient error on attempt %d/%d: %s",
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt < self.max_retries:
                    time.sleep(self.backoff_seconds * (2 ** (attempt - 1)))
            except APIStatusError as exc:
                last_error = exc
                if exc.status_code >= 500 and attempt < self.max_retries:
                    logger.warning(
                        "OpenAI 5xx (%d) on attempt %d/%d; retrying",
                        exc.status_code,
                        attempt,
                        self.max_retries,
                    )
                    time.sleep(self.backoff_seconds * (2 ** (attempt - 1)))
                else:
                    raise OpenAIGenerationError(
                        f"OpenAI API error (HTTP {exc.status_code}): {exc.message}"
                    ) from exc

        raise OpenAIGenerationError(
            f"OpenAI request failed after {self.max_retries} attempts: {last_error}"
        )
