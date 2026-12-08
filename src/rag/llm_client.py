"""Swappable LLM client interface with Groq free-tier implementation."""

from __future__ import annotations

from typing import Protocol

from groq import APITimeoutError, Groq, RateLimitError

from src.config import settings


class LLMConfigurationError(RuntimeError):
    """Raised when the LLM provider is not configured (e.g., missing API key)."""


class LLMRateLimitError(RuntimeError):
    """Raised when the LLM provider returns a rate-limit error (HTTP 429)."""


class LLMTimeoutError(RuntimeError):
    """Raised when the LLM provider request times out."""


class LLMClient(Protocol):
    """Protocol for swappable chat completion providers."""

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generate a completion from system and user prompts."""
        ...


class GroqLLMClient:
    """Groq free-tier LLM client with bounded timeout and error mapping."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        timeout_seconds: float = 4.0,
    ) -> None:
        self.api_key = (api_key if api_key is not None else settings.groq_api_key).strip()
        self.model = model or settings.groq_model
        self.temperature = (
            temperature if temperature is not None else settings.groq_temperature
        )
        self.max_tokens = (
            max_tokens if max_tokens is not None else settings.groq_max_tokens
        )
        self.timeout_seconds = timeout_seconds

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Call Groq chat completions API and return stripped text."""
        if not self.api_key or self.api_key == "your_groq_api_key_here":
            raise LLMConfigurationError(
                "GROQ_API_KEY is missing or unset. Configure it in .env."
            )

        client = Groq(api_key=self.api_key, timeout=self.timeout_seconds)
        try:
            completion = client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=self.temperature,
                max_tokens=self.max_tokens,
            )
        except RateLimitError as exc:
            raise LLMRateLimitError(
                "Groq free-tier rate limit reached. Please try again shortly."
            ) from exc
        except APITimeoutError as exc:
            raise LLMTimeoutError(
                "Groq request timed out before completing."
            ) from exc

        content = completion.choices[0].message.content or ""
        return content.strip()
