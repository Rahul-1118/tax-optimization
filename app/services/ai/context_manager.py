"""Conversation context-window management, follow-up detection & rolling summary."""

from __future__ import annotations

import re
from dataclasses import dataclass

_FOLLOWUP_RE = re.compile(
    r"\b(example|more|elaborate|explain that|what if|how about|that|this|those|same|why|again|detail|compare them|and for|instead)\b",
    re.I,
)


@dataclass(frozen=True)
class ManagedContext:
    """Bounded conversation window plus compact summary of older turns."""

    recent_history: list[dict[str, str]]
    older_summary: str
    retrieval_hint: str
    summarised_count: int


def is_followup_question(question: str) -> bool:
    """Heuristic detecting elliptical follow-ups referencing earlier turns."""
    cleaned = (question or "").strip()
    if not cleaned:
        return False
    if len(cleaned.split()) <= 7 and _FOLLOWUP_RE.search(cleaned):
        return True
    return bool(re.match(r"^(what if|and what|give me an example|how much|why|tell me more)\b", cleaned, re.I))


def build_managed_context(
    *,
    question: str,
    full_history: list[dict[str, str]],
    max_recent_messages: int = 8,
) -> ManagedContext:
    """Trim history to a bounded window and summarise older user questions cleanly."""
    clean_history = [
        {"role": m["role"], "content": str(m.get("content", ""))}
        for m in full_history
        if m.get("role") in ("user", "assistant") and m.get("content")
    ]

    if len(clean_history) > max_recent_messages:
        older = clean_history[:-max_recent_messages]
        recent = clean_history[-max_recent_messages:]
        earlier_topics: list[str] = []
        for item in older:
            if item["role"] == "user":
                snippet = item["content"].replace("\n", " ").strip()[:110]
                if snippet and snippet not in earlier_topics:
                    earlier_topics.append(snippet)
        summary_lines = [f"- {t}" for t in earlier_topics[-6:]]
        older_summary = (
            "Earlier topics discussed in this thread (for continuity):\n"
            + "\n".join(summary_lines)
            if summary_lines
            else ""
        )
        summarised_count = len(older)
    else:
        recent = clean_history
        older_summary = ""
        summarised_count = 0

    # Derive retrieval hint from the most recent user/assistant turns for follow-ups
    retrieval_hint = ""
    if recent and is_followup_question(question):
        last_user = next(
            (m["content"] for m in reversed(recent) if m["role"] == "user"), ""
        )
        retrieval_hint = last_user[:240]

    return ManagedContext(
        recent_history=recent,
        older_summary=older_summary,
        retrieval_hint=retrieval_hint,
        summarised_count=summarised_count,
    )
