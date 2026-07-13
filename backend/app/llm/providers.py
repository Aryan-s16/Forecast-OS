"""Explicit structured-output providers for Phase 7 intelligence.

Remote providers are never contacted unless selected for a run and their own API
key is configured. The default deterministic provider remains fully local.
"""

import json
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.core.config import Settings, get_settings


class ProviderError(RuntimeError):
    """A user-correctable external provider configuration or response failure."""


class StructuredProvider(Protocol):
    name: str
    model: str

    def generate_json(self, *, schema_name: str, schema: dict[str, Any], system: str, user: str) -> dict[str, Any]: ...


def _post_json(url: str, *, headers: dict[str, str], payload: dict[str, Any], timeout_seconds: int) -> dict[str, Any]:
    request = Request(
        url,
        data=json.dumps(payload, separators=(",", ":")).encode(),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310 - fixed provider URLs only
            body = response.read().decode()
    except HTTPError as exc:
        detail = exc.read().decode(errors="replace")[:800]
        raise ProviderError(f"Provider returned HTTP {exc.code}: {detail}") from exc
    except URLError as exc:
        raise ProviderError(f"Provider request failed: {exc.reason}") from exc
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as exc:
        raise ProviderError("Provider returned invalid JSON.") from exc
    if not isinstance(parsed, dict):
        raise ProviderError("Provider returned an unexpected response shape.")
    return parsed


@dataclass(frozen=True)
class OpenAIResponsesProvider:
    api_key: str
    model: str
    timeout_seconds: int
    name: str = "openai"

    def generate_json(self, *, schema_name: str, schema: dict[str, Any], system: str, user: str) -> dict[str, Any]:
        response = _post_json(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": f"Bearer {self.api_key}"},
            payload={
                "model": self.model,
                "input": [
                    {"role": "system", "content": [{"type": "input_text", "text": system}]},
                    {"role": "user", "content": [{"type": "input_text", "text": user}]},
                ],
                "text": {"format": {"type": "json_schema", "name": schema_name, "strict": True, "schema": schema}},
            },
            timeout_seconds=self.timeout_seconds,
        )
        fragments: list[str] = []
        for output in response.get("output", []):
            for content in output.get("content", []):
                if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    fragments.append(content["text"])
        raw_text = "".join(fragments) or response.get("output_text", "")
        return _decode_object(raw_text, provider=self.name)


@dataclass(frozen=True)
class GeminiGenerateContentProvider:
    api_key: str
    model: str
    timeout_seconds: int
    name: str = "gemini"

    def generate_json(self, *, schema_name: str, schema: dict[str, Any], system: str, user: str) -> dict[str, Any]:
        response = _post_json(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            headers={"x-goog-api-key": self.api_key},
            payload={
                "contents": [{"role": "user", "parts": [{"text": f"{system}\n\n{user}"}]}],
                "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema},
            },
            timeout_seconds=self.timeout_seconds,
        )
        candidates = response.get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        raw_text = "".join(part.get("text", "") for part in parts if isinstance(part.get("text"), str))
        return _decode_object(raw_text, provider=self.name)


def _decode_object(raw_text: str, *, provider: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ProviderError(f"{provider} did not return the requested structured JSON.") from exc
    if not isinstance(parsed, dict):
        raise ProviderError(f"{provider} returned structured output that is not an object.")
    return parsed


def configured_provider(name: str, settings: Settings | None = None) -> StructuredProvider:
    settings = settings or get_settings()
    if name == "openai":
        if not settings.openai_api_key:
            raise ProviderError("OpenAI is selected but FORECASTOS_OPENAI_API_KEY is not configured.")
        return OpenAIResponsesProvider(settings.openai_api_key, settings.openai_model, settings.intelligence_timeout_seconds)
    if name == "gemini":
        if not settings.gemini_api_key:
            raise ProviderError("Gemini is selected but FORECASTOS_GEMINI_API_KEY is not configured.")
        return GeminiGenerateContentProvider(settings.gemini_api_key, settings.gemini_model, settings.intelligence_timeout_seconds)
    raise ProviderError("The deterministic provider is executed locally and does not use a remote provider adapter.")


def configured_model(name: str, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    if name == "openai":
        return settings.openai_model
    if name == "gemini":
        return settings.gemini_model
    return "deterministic-policy.v1"
