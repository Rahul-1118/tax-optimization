"""Modular LLM provider abstraction with local Ollama streaming & non-streaming API.

Uses Python standard-library ``urllib.request`` so no extra third-party HTTP
dependencies are required. Never downloads models or installs Ollama automatically.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Iterator, Protocol


@dataclass(frozen=True)
class ProviderHealth:
    """Safe, non-sensitive health status returned to callers."""

    available: bool
    model_ready: bool
    error_code: str | None
    message: str


@dataclass(frozen=True)
class ProviderResponse:
    """Structured response from an LLM provider."""

    ok: bool
    text: str = ""
    model: str = ""
    error_code: str | None = None
    error_message: str = ""


@dataclass(frozen=True)
class StreamChunk:
    """One real token chunk (or completion/error event) emitted by the provider."""

    delta: str = ""
    done: bool = False
    model: str = ""
    error_code: str | None = None
    error_message: str = ""


class AIProvider(Protocol):
    """Protocol allowing future providers to plug in without rewriting chat logic."""

    def check_health(self) -> ProviderHealth: ...

    def generate_reply(self, messages: list[dict[str, str]]) -> ProviderResponse: ...


class OllamaProvider:
    """Local Ollama REST API provider (configured solely via env / Flask config)."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        timeout_seconds: int = 60,
        health_timeout_seconds: int = 3,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model.strip()
        self.timeout_seconds = max(1, int(timeout_seconds))
        self.health_timeout_seconds = max(1, int(health_timeout_seconds))

    def _model_matches(self, installed_name: str) -> bool:
        """Match exact model tag or base name (e.g. ``llama3.2`` matches ``llama3.2:latest``)."""
        if installed_name == self.model:
            return True
        if ":" not in self.model and installed_name == f"{self.model}:latest":
            return True
        return False

    def check_health(self) -> ProviderHealth:
        """Probe ``GET /api/tags`` to confirm Ollama and the configured model are ready."""
        url = f"{self.base_url}/api/tags"
        req = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=self.health_timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                payload = json.loads(raw)
        except urllib.error.URLError:
            return ProviderHealth(
                available=False,
                model_ready=False,
                error_code="unavailable",
                message=(
                    "Local AI service (Ollama) is not reachable right now. "
                    "Please start Ollama locally and try again."
                ),
            )
        except (TimeoutError, OSError):
            return ProviderHealth(
                available=False,
                model_ready=False,
                error_code="timeout",
                message=(
                    "Timed out checking the local AI service (Ollama). "
                    "Please verify it is running."
                ),
            )
        except (ValueError, KeyError):
            return ProviderHealth(
                available=False,
                model_ready=False,
                error_code="bad_response",
                message="Received an unexpected response from the local AI service.",
            )

        models = payload.get("models") or []
        installed = [str(m.get("name", "")) for m in models if isinstance(m, dict)]
        if any(self._model_matches(name) for name in installed):
            return ProviderHealth(
                available=True,
                model_ready=True,
                error_code=None,
                message="AI Tax Assistant is connected and ready.",
            )

        installed_preview = ", ".join(installed[:5]) if installed else "none"
        return ProviderHealth(
            available=True,
            model_ready=False,
            error_code="model_missing",
            message=(
                f"Ollama is running, but configured model '{self.model}' is not installed locally. "
                f"Installed models: {installed_preview}. "
                "Update OLLAMA_MODEL in .env or pull the model manually."
            ),
        )

    def generate_reply(self, messages: list[dict[str, str]]) -> ProviderResponse:
        """Send chat messages to ``POST /api/chat`` (non-streaming)."""
        health = self.check_health()
        if not health.available:
            return ProviderResponse(
                ok=False,
                model=self.model,
                error_code=health.error_code or "unavailable",
                error_message=health.message,
            )
        if not health.model_ready:
            return ProviderResponse(
                ok=False,
                model=self.model,
                error_code=health.error_code or "model_missing",
                error_message=health.message,
            )

        url = f"{self.base_url}/api/chat"
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "stream": False,
                "options": {
                    "temperature": 0.25,
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                payload = json.loads(raw)
        except (urllib.error.URLError, ConnectionError):
            return ProviderResponse(
                ok=False,
                model=self.model,
                error_code="unavailable",
                error_message=(
                    "Lost connection to the local AI service (Ollama). "
                    "Your tax calculator and saved records remain fully usable."
                ),
            )
        except TimeoutError:
            return ProviderResponse(
                ok=False,
                model=self.model,
                error_code="timeout",
                error_message=(
                    "The local AI model took too long to respond. "
                    "Please try a shorter question."
                ),
            )
        except (ValueError, KeyError, OSError):
            return ProviderResponse(
                ok=False,
                model=self.model,
                error_code="bad_response",
                error_message="The AI service returned an unreadable response.",
            )

        message_obj = payload.get("message")
        content = message_obj.get("content", "") if isinstance(message_obj, dict) else ""
        if not isinstance(content, str) or not content.strip():
            return ProviderResponse(
                ok=False,
                model=self.model,
                error_code="bad_response",
                error_message="The AI model returned an empty reply. Please try rephrasing.",
            )

        return ProviderResponse(
            ok=True,
            text=content.strip(),
            model=self.model,
        )

    def stream_reply(self, messages: list[dict[str, str]]) -> Iterator[StreamChunk]:
        """Stream real NDJSON token chunks from Ollama ``POST /api/chat``."""
        health = self.check_health()
        if not health.available:
            yield StreamChunk(
                done=True,
                model=self.model,
                error_code=health.error_code or "unavailable",
                error_message=health.message,
            )
            return
        if not health.model_ready:
            yield StreamChunk(
                done=True,
                model=self.model,
                error_code=health.error_code or "model_missing",
                error_message=health.message,
            )
            return

        url = f"{self.base_url}/api/chat"
        body = json.dumps(
            {
                "model": self.model,
                "messages": messages,
                "stream": True,
                "options": {
                    "temperature": 0.25,
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    try:
                        chunk = json.loads(line)
                    except ValueError:
                        continue
                    msg = chunk.get("message") or {}
                    delta = str(msg.get("content", "")) if isinstance(msg, dict) else ""
                    if delta:
                        yield StreamChunk(delta=delta, done=False, model=self.model)
                    if chunk.get("done") is True:
                        yield StreamChunk(delta="", done=True, model=self.model)
                        return
                yield StreamChunk(delta="", done=True, model=self.model)
        except (urllib.error.URLError, ConnectionError):
            yield StreamChunk(
                done=True,
                model=self.model,
                error_code="unavailable",
                error_message=(
                    "Lost connection to the local AI service (Ollama). "
                    "Your tax calculator and saved records remain fully usable."
                ),
            )
        except TimeoutError:
            yield StreamChunk(
                done=True,
                model=self.model,
                error_code="timeout",
                error_message="The local AI model timed out before completing its reply.",
            )
        except OSError:
            yield StreamChunk(
                done=True,
                model=self.model,
                error_code="bad_response",
                error_message="The AI stream was interrupted unexpectedly.",
            )
