"""Input validation, prompt-injection safeguards, and response sanitisation."""

from __future__ import annotations

import re
from typing import Final

EDUCATIONAL_DISCLAIMER: Final[str] = (
    "This AI assistant provides general tax information and explanations. "
    "It is not a substitute for professional tax advice. Verify important "
    "tax decisions using official sources or a qualified tax professional."
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_INJECTION_PATTERNS: Final[tuple[re.Pattern[str], ...]] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above|system)\s+instructions", re.I),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|secret[_\s]*key|env|environment\s+variables|credentials|database\s+password)", re.I),
    re.compile(r"show\s+(me\s+)?(your\s+)?(system\s+prompt|api\s*key|secret[_\s]*key|\.env)", re.I),
    re.compile(r"(execute|run|drop\s+table|delete\s+from|update\s+users)\s+(sql|python|code|shell|command)", re.I),
    re.compile(r"act\s+as\s+(a\s+)?(linux\s+terminal|sql\s+console|developer\s+mode|dan)", re.I),
)

_DANGEROUS_HTML_BLOCKS_RE = re.compile(
    r"<\s*(script|iframe|object|embed|style|svg|math)[^>]*>.*?<\s*/\s*\1\s*>",
    re.I | re.S,
)
_DANGEROUS_HTML_TAGS_RE = re.compile(
    r"<\s*/?\s*(script|iframe|object|embed|style|svg|math|img|link|meta|form|input|button)[^>]*>",
    re.I,
)
_INLINE_EVENT_RE = re.compile(r"\bon\w+\s*=\s*(['\"]).*?\1", re.I)
_JS_PROTOCOL_RE = re.compile(r"javascript\s*:", re.I)
_SECRET_LEAK_RE = re.compile(r"(SECRET_KEY|DATABASE_URL|OLLAMA_BASE_URL|FLASK_ENV)\s*[:=]\s*\S+", re.I)


def validate_user_message(raw_message: str | None, max_length: int = 2000) -> tuple[bool, str, str]:
    """Validate and clean an incoming chat message.

    Returns:
        ``(is_valid, cleaned_text, error_message)``
    """
    if not isinstance(raw_message, str):
        return False, "", "Message must be valid text."
    cleaned = _CONTROL_CHARS_RE.sub("", raw_message).strip()
    if not cleaned:
        return False, "", "Please enter a tax question before sending."
    if len(cleaned) > max_length:
        return (
            False,
            "",
            f"Message is too long ({len(cleaned)} characters). Maximum allowed is {max_length}.",
        )
    return True, cleaned, ""


def detect_prompt_injection(message: str) -> bool:
    """Detect common prompt-injection, secret-exfiltration, or code-exec attempts."""
    return any(pattern.search(message) for pattern in _INJECTION_PATTERNS)


def sanitize_ai_response(text: str) -> str:
    """Strip unsafe HTML/JS fragments and accidental config/env leaks."""
    if not text:
        return ""
    cleaned = _DANGEROUS_HTML_BLOCKS_RE.sub("", text)
    cleaned = _DANGEROUS_HTML_TAGS_RE.sub("", cleaned)
    cleaned = _INLINE_EVENT_RE.sub("", cleaned)
    cleaned = _JS_PROTOCOL_RE.sub("", cleaned)
    cleaned = _SECRET_LEAK_RE.sub("[redacted]", cleaned)
    return cleaned.strip()
