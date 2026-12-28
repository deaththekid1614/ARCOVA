
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx

from app.config import settings


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class TextProviderError(RuntimeError):
    """Base exception for text-provider failures."""


class TextProviderConfigurationError(TextProviderError):
    """Raised when provider configuration is missing or invalid."""


class TextProviderAuthenticationError(TextProviderError):
    """Raised when the provider rejects authentication."""


class TextProviderRateLimitError(TextProviderError):
    """Raised when the provider continues rejecting requests due to rate limits."""


class TextProviderResponseError(TextProviderError):
    """Raised when the provider returns an invalid or unusable response."""


# ---------------------------------------------------------------------------
# Result contract
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TextGenerationResult:
    """Normalized response returned by a text-generation provider."""

    content: str
    provider: str
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    request_id: str | None = None


# ---------------------------------------------------------------------------
# Provider interface
# ---------------------------------------------------------------------------

class TextProvider(Protocol):
    """Interface expected by ARCOVA's lesson-generation services."""

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        response_format_json: bool = True,
    ) -> TextGenerationResult:
        ...


# ---------------------------------------------------------------------------
# OpenAI-compatible implementation
# ---------------------------------------------------------------------------

class OpenAICompatibleTextProvider:
    """
    Synchronous OpenAI-compatible chat-completions client.

    This implementation uses HTTPX directly and does not require an
    additional provider SDK.

    Configuration is read from the existing ARCOVA settings:

        AI_TEXT_PROVIDER
        AI_TEXT_API_KEY
        AI_TEXT_MODEL
        AI_TEXT_API_BASE_URL
        AI_TEXT_TIMEOUT_SECONDS
        AI_TEXT_MAX_RETRIES
        AI_TEXT_MAX_OUTPUT_TOKENS

    An injected HTTPX client can be used for isolated tests.
    """

    TRANSIENT_STATUS_CODES = {
        408,
        409,
        425,
        429,
        500,
        502,
        503,
        504,
    }

    def __init__(
        self,
        *,
        provider: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int | None = None,
        max_retries: int | None = None,
        max_output_tokens: int | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.provider = (
            provider if provider is not None
            else getattr(settings, "AI_TEXT_PROVIDER", None)
        )

        self.api_key = (
            api_key if api_key is not None
            else getattr(settings, "AI_TEXT_API_KEY", None)
        )

        self.model = (
            model if model is not None
            else getattr(settings, "AI_TEXT_MODEL", None)
        )

        self.base_url = (
            base_url if base_url is not None
            else getattr(settings, "AI_TEXT_API_BASE_URL", None)
        )

        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else getattr(settings, "AI_TEXT_TIMEOUT_SECONDS", 60)
        )

        self.max_retries = (
            max_retries
            if max_retries is not None
            else getattr(settings, "AI_TEXT_MAX_RETRIES", 2)
        )

        self.max_output_tokens = (
            max_output_tokens
            if max_output_tokens is not None
            else getattr(settings, "AI_TEXT_MAX_OUTPUT_TOKENS", 4096)
        )

        self._http_client = http_client
        self._owns_http_client = http_client is None

        self._validate_configuration()

        self.provider = str(self.provider).strip().lower()
        self.model = str(self.model).strip()
        self.base_url = self._normalize_base_url(str(self.base_url))

    # -----------------------------------------------------------------------
    # Configuration
    # -----------------------------------------------------------------------

    def _validate_configuration(self) -> None:
        if not self.provider:
            raise TextProviderConfigurationError(
                "AI_TEXT_PROVIDER is not configured."
            )

        if not self.model:
            raise TextProviderConfigurationError(
                "AI_TEXT_MODEL is not configured."
            )

        if not isinstance(self.timeout_seconds, (int, float)):
            raise TextProviderConfigurationError(
                "AI_TEXT_TIMEOUT_SECONDS must be numeric."
            )

        if self.timeout_seconds <= 0:
            raise TextProviderConfigurationError(
                "AI_TEXT_TIMEOUT_SECONDS must be greater than zero."
            )

        if not isinstance(self.max_retries, int):
            raise TextProviderConfigurationError(
                "AI_TEXT_MAX_RETRIES must be an integer."
            )

        if not 0 <= self.max_retries <= 5:
            raise TextProviderConfigurationError(
                "AI_TEXT_MAX_RETRIES must be between 0 and 5."
            )

        if not isinstance(self.max_output_tokens, int):
            raise TextProviderConfigurationError(
                "AI_TEXT_MAX_OUTPUT_TOKENS must be an integer."
            )

        if not 1 <= self.max_output_tokens <= 32768:
            raise TextProviderConfigurationError(
                "AI_TEXT_MAX_OUTPUT_TOKENS must be between 1 and 32768."
            )

        provider_name = str(self.provider).strip().lower()

        supported_providers = {
            "openai",
            "openai-compatible",
            "openai_compatible",
        }

        if provider_name not in supported_providers:
            raise TextProviderConfigurationError(
                f"Unsupported AI text provider: {provider_name!r}."
            )

        if provider_name == "openai" and not self.api_key:
            raise TextProviderConfigurationError(
                "AI_TEXT_API_KEY is required for the OpenAI provider."
            )

        if not self.base_url:
            if provider_name == "openai":
                self.base_url = "https://api.openai.com/v1"
            else:
                raise TextProviderConfigurationError(
                    "AI_TEXT_API_BASE_URL is required for an "
                    "OpenAI-compatible provider."
                )

    @staticmethod
    def _normalize_base_url(base_url: str) -> str:
        value = base_url.strip().rstrip("/")

        if not value:
            raise TextProviderConfigurationError(
                "The AI text provider base URL cannot be empty."
            )

        parsed = urlparse(value)

        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise TextProviderConfigurationError(
                "AI_TEXT_API_BASE_URL must be a valid HTTP or HTTPS URL."
            )

        if parsed.username or parsed.password:
            raise TextProviderConfigurationError(
                "Credentials must not be embedded in the provider URL."
            )

        if value.endswith("/chat/completions"):
            return value

        return f"{value}/chat/completions"

    # -----------------------------------------------------------------------
    # HTTP client lifecycle
    # -----------------------------------------------------------------------

    def close(self) -> None:
        """Close the client only when this provider created it."""

        if self._owns_http_client and self._http_client is not None:
            self._http_client.close()
            self._http_client = None

    def __enter__(self) -> OpenAICompatibleTextProvider:
        return self

    def __exit__(self, exc_type: Any, exc_value: Any, traceback: Any) -> None:
        self.close()

    def _get_http_client(self) -> httpx.Client:
        if self._http_client is None:
            self._http_client = httpx.Client(
                timeout=httpx.Timeout(float(self.timeout_seconds)),
            )

        return self._http_client

    # -----------------------------------------------------------------------
    # Request construction
    # -----------------------------------------------------------------------

    def _build_headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        return headers

    def _build_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        response_format_json: bool,
    ) -> dict[str, Any]:
        if not system_prompt.strip():
            raise ValueError("The system prompt cannot be empty.")

        if not user_prompt.strip():
            raise ValueError("The user prompt cannot be empty.")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],
            "temperature": 0.2,
            "max_tokens": self.max_output_tokens,
        }

        if response_format_json:
            payload["response_format"] = {
                "type": "json_object",
            }

        # Groq's GPT-OSS models spend completion tokens on reasoning by
        # default. In JSON mode that can exhaust the completion budget before
        # a document is emitted, which Groq rejects with json_validate_failed.
        # Hide reasoning and use low effort for ARCOVA's bounded schema tasks.
        if (
            "api.groq.com" in (self.base_url or "").lower()
            and self.model.startswith("openai/gpt-oss-")
        ):
            payload["reasoning_format"] = "hidden"
            payload["reasoning_effort"] = "low"

        return payload

    # -----------------------------------------------------------------------
    # Response parsing
    # -----------------------------------------------------------------------

    @staticmethod
    def _extract_content(response_data: Any) -> str:
        if not isinstance(response_data, dict):
            raise TextProviderResponseError(
                "The AI provider returned an invalid response structure."
            )

        choices = response_data.get("choices")

        if not isinstance(choices, list) or not choices:
            raise TextProviderResponseError(
                "The AI provider returned no completion choices."
            )

        first_choice = choices[0]

        if not isinstance(first_choice, dict):
            raise TextProviderResponseError(
                "The AI provider returned an invalid completion choice."
            )

        message = first_choice.get("message")

        if not isinstance(message, dict):
            raise TextProviderResponseError(
                "The AI provider returned no valid message."
            )

        content = message.get("content")

        if isinstance(content, str):
            result = content.strip()

        elif isinstance(content, list):
            text_parts: list[str] = []

            for part in content:
                if not isinstance(part, dict):
                    continue

                if part.get("type") == "text":
                    text_value = part.get("text")

                    if isinstance(text_value, str):
                        text_parts.append(text_value)

            result = "".join(text_parts).strip()

        else:
            result = ""

        if not result:
            raise TextProviderResponseError(
                "The AI provider returned an empty completion."
            )

        return result

    @staticmethod
    def _extract_usage(response_data: dict[str, Any]) -> dict[str, int]:
        usage = response_data.get("usage")

        if not isinstance(usage, dict):
            return {}

        normalized: dict[str, int] = {}

        field_mapping = {
            "prompt_tokens": "prompt_tokens",
            "completion_tokens": "completion_tokens",
            "total_tokens": "total_tokens",
        }

        for source_key, target_key in field_mapping.items():
            value = usage.get(source_key)

            if isinstance(value, int) and value >= 0:
                normalized[target_key] = value

        return normalized

    # -----------------------------------------------------------------------
    # Error handling and retries
    # -----------------------------------------------------------------------

    def _raise_for_status(self, response: httpx.Response) -> None:
        status = response.status_code

        if status in {401, 403}:
            raise TextProviderAuthenticationError(
                f"The AI provider rejected authentication (HTTP {status})."
            )

        if status == 429:
            raise TextProviderRateLimitError(
                "The AI provider rate limit was exceeded."
            )

        if status >= 400:
            raise TextProviderError(
                f"The AI provider request failed (HTTP {status})."
            )

    @staticmethod
    def _retry_delay(attempt: int) -> float:
        """Capped exponential backoff: 1, 2, 4, 8 seconds."""

        return min(2 ** attempt, 8)

    # -----------------------------------------------------------------------
    # Public generation method
    # -----------------------------------------------------------------------

    def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        response_format_json: bool = True,
    ) -> TextGenerationResult:
        """
        Generate text through an OpenAI-compatible chat-completions endpoint.

        Retries are limited to transient network errors and selected HTTP
        status codes. Authentication and configuration failures are not
        retried.
        """

        payload = self._build_payload(
            system_prompt,
            user_prompt,
            response_format_json=response_format_json,
        )

        client = self._get_http_client()
        headers = self._build_headers()

        last_error: Exception | None = None

        for attempt in range(self.max_retries + 1):
            try:
                response = client.post(
                    self.base_url,
                    headers=headers,
                    json=payload,
                )

                if response.status_code in self.TRANSIENT_STATUS_CODES:
                    if attempt < self.max_retries:
                        time.sleep(self._retry_delay(attempt))
                        continue

                    if response.status_code == 429:
                        raise TextProviderRateLimitError(
                            "The AI provider continued returning rate limits "
                            "after the configured retries."
                        )

                    raise TextProviderError(
                        "The AI provider remained temporarily unavailable "
                        f"(HTTP {response.status_code})."
                    )

                self._raise_for_status(response)

                try:
                    response_data = response.json()
                except ValueError as exc:
                    raise TextProviderResponseError(
                        "The AI provider returned invalid JSON."
                    ) from exc

                content = self._extract_content(response_data)

                returned_model = response_data.get("model")

                if not isinstance(returned_model, str) or not returned_model:
                    returned_model = self.model

                request_id = response.headers.get("x-request-id")

                return TextGenerationResult(
                    content=content,
                    provider=self.provider,
                    model=returned_model,
                    usage=self._extract_usage(response_data),
                    request_id=request_id,
                )

            except (TextProviderAuthenticationError, TextProviderResponseError):
                raise

            except TextProviderRateLimitError:
                raise

            except TextProviderError:
                raise

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_error = exc

                if attempt >= self.max_retries:
                    break

                time.sleep(self._retry_delay(attempt))

            except httpx.RequestError as exc:
                raise TextProviderError(
                    "The AI provider request could not be completed."
                ) from exc

        raise TextProviderError(
            "The AI provider request failed after the configured retries."
        ) from last_error


def create_configured_text_provider(
    role: str,
    *,
    max_output_tokens: int | None = None,
) -> OpenAICompatibleTextProvider | None:
    """Build the configured provider for one director role.

    Role-specific values take precedence. The old shared AI_TEXT_* settings
    remain a fallback for existing deployments. A partially configured role
    does not silently borrow another role's credentials.
    """
    prefixes = {
        "lesson_director": "AI_LESSON_DIRECTOR_TEXT",
        "visual_director": "AI_VISUAL_DIRECTOR_TEXT",
    }
    prefix = prefixes.get(role)
    if prefix is None:
        raise ValueError(f"Unknown AI text director role: {role!r}.")

    role_values = {
        "provider": getattr(settings, f"{prefix}_PROVIDER", None),
        "api_key": getattr(settings, f"{prefix}_API_KEY", None),
        "model": getattr(settings, f"{prefix}_MODEL", None),
        "base_url": getattr(settings, f"{prefix}_API_BASE_URL", None),
    }
    role_configured = any(value and str(value).strip() for value in role_values.values())
    if role_configured:
        values = role_values
    else:
        values = {
            "provider": getattr(settings, "AI_TEXT_PROVIDER", None),
            "api_key": getattr(settings, "AI_TEXT_API_KEY", None),
            "model": getattr(settings, "AI_TEXT_MODEL", None),
            "base_url": getattr(settings, "AI_TEXT_API_BASE_URL", None),
        }

    if not all(value and str(value).strip() for value in values.values()):
        return None

    return OpenAICompatibleTextProvider(
        **values,
        max_output_tokens=max_output_tokens,
    )
