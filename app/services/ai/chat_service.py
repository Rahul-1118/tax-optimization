"""Orchestration service for the conversational AI Tax Assistant.

Supports multi-turn context management, RAG retrieval with follow-up carryover,
controlled read-only tool execution, real SSE streaming, regeneration, search,
clearing, and user feedback — all reusing Phase 3–7 deterministic engines.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Iterator

from flask import abort, current_app
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.chat import ChatConversation, ChatMessage, ChatMessageFeedback
from app.models.user import User
from app.services.ai.context_manager import build_managed_context
from app.services.ai.knowledge_service import KnowledgeEntry, retrieve_relevant_knowledge
from app.services.ai.prompt_builder import build_chat_messages
from app.services.ai.provider import AIProvider, OllamaProvider
from app.services.ai.safety import (
    EDUCATIONAL_DISCLAIMER,
    detect_prompt_injection,
    sanitize_ai_response,
    validate_user_message,
)
from app.services.ai.tax_context_service import build_verified_tax_context
from app.services.ai.tools import execute_tool, select_tools_for_question
from app.services.authorization import ensure_owner
from app.services.library_service import retrieve_library_documents
from app.services.rate_limiter import SlidingWindowRateLimiter
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR

chat_rate_limiter = SlidingWindowRateLimiter(max_attempts=20, window_seconds=60)

VALID_FEEDBACK_RATINGS = frozenset({"helpful", "not_helpful", "incorrect_tax"})


class ChatServiceError(Exception):
    """Safe domain error for chat operations."""


def get_default_provider() -> AIProvider:
    """Instantiate the configured local Ollama provider from Flask app config."""
    return OllamaProvider(
        base_url=str(current_app.config.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")),
        model=str(current_app.config.get("OLLAMA_MODEL", "llama3.2")),
        timeout_seconds=int(current_app.config.get("OLLAMA_TIMEOUT_SECONDS", 60)),
    )


def list_user_conversations(user_id: int, search_query: str = "") -> list[ChatConversation]:
    """List user-owned conversations, optionally filtered by title or message text."""
    cleaned = (search_query or "").strip()
    base = ChatConversation.query.filter_by(user_id=user_id)
    if cleaned:
        pattern = f"%{cleaned}%"
        msg_conv_ids = (
            db.session.query(ChatMessage.conversation_id)
            .filter(ChatMessage.user_id == user_id, ChatMessage.content.ilike(pattern))
            .subquery()
        )
        base = base.filter(
            or_(
                ChatConversation.title.ilike(pattern),
                ChatConversation.id.in_(db.session.query(msg_conv_ids.c.conversation_id)),
            )
        )
    return base.order_by(ChatConversation.updated_at.desc(), ChatConversation.id.desc()).all()


def get_conversation_for_user(conv_id: int, user_id: int) -> ChatConversation:
    conv = db.session.get(ChatConversation, conv_id)
    if conv is None:
        abort(404)
    ensure_owner(conv.user_id, acting_user_id=user_id)
    return conv


def create_conversation(
    user_id: int,
    *,
    title: str = "New Tax Chat",
    financial_year: str = DEFAULT_FINANCIAL_YEAR,
) -> ChatConversation:
    clean_title = (title or "New Tax Chat").strip()[:120] or "New Tax Chat"
    conv = ChatConversation(
        user_id=user_id,
        title=clean_title,
        financial_year=financial_year,
    )
    try:
        db.session.add(conv)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ChatServiceError("Could not create a new conversation.") from exc
    return conv


def rename_conversation(conv: ChatConversation, user_id: int, new_title: str) -> ChatConversation:
    ensure_owner(conv.user_id, acting_user_id=user_id)
    cleaned = (new_title or "").strip()[:120]
    if not cleaned:
        raise ChatServiceError("Conversation title cannot be empty.")
    conv.title = cleaned
    conv.updated_at = datetime.now(timezone.utc)
    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ChatServiceError("Could not rename conversation.") from exc
    return conv


def clear_conversation_messages(conv: ChatConversation, user_id: int) -> None:
    """Clear all messages inside a conversation while keeping the thread."""
    ensure_owner(conv.user_id, acting_user_id=user_id)
    try:
        ChatMessage.query.filter_by(conversation_id=conv.id, user_id=user_id).delete(
            synchronize_session=False
        )
        conv.title = "New Tax Chat"
        conv.updated_at = datetime.now(timezone.utc)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ChatServiceError("Could not clear conversation.") from exc


def delete_conversation(conv: ChatConversation, user_id: int) -> None:
    ensure_owner(conv.user_id, acting_user_id=user_id)
    try:
        db.session.delete(conv)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ChatServiceError("Could not delete conversation.") from exc


def save_message_feedback(
    *,
    user_id: int,
    message_id: int,
    rating: str,
    comment: str | None = None,
) -> dict[str, Any]:
    """Record or update user feedback on an assistant message owned by the user."""
    cleaned_rating = (rating or "").strip().lower()
    if cleaned_rating not in VALID_FEEDBACK_RATINGS:
        raise ChatServiceError("Invalid feedback rating.")
    msg = db.session.get(ChatMessage, message_id)
    if msg is None:
        abort(404)
    ensure_owner(msg.user_id, acting_user_id=user_id)
    if msg.role != "assistant":
        raise ChatServiceError("Feedback can only be recorded on assistant messages.")

    cleaned_comment = (comment or "").strip()[:500] or None
    existing = ChatMessageFeedback.query.filter_by(
        user_id=user_id, message_id=message_id
    ).first()
    if existing:
        existing.rating = cleaned_rating
        existing.comment = cleaned_comment
        existing.updated_at = datetime.now(timezone.utc)
    else:
        existing = ChatMessageFeedback(
            user_id=user_id,
            message_id=message_id,
            rating=cleaned_rating,
            comment=cleaned_comment,
        )
        db.session.add(existing)

    try:
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ChatServiceError("Could not save feedback.") from exc

    return {"message_id": message_id, "rating": existing.rating, "comment": existing.comment}


def _build_offline_fallback(
    *,
    error_message: str,
    knowledge_entries: list[KnowledgeEntry],
    tax_context_text: str,
) -> str:
    """Provide honest, useful verified context when local Ollama is offline."""
    parts = [
        f"**Local AI Status:** {error_message}",
        "",
        "Your calculator, income records, and deduction optimiser remain fully available. "
        "Here is verified FY 2025–26 reference information related to your question:",
    ]
    if tax_context_text:
        parts.extend(["", tax_context_text])
    for entry in knowledge_entries[:2]:
        parts.extend(["", f"**{entry.topic}** ({entry.source_name}): {entry.summary}"])
    parts.extend(["", f"*{EDUCATIONAL_DISCLAIMER}*"])
    return "\n".join(parts)


def serialise_message(msg: ChatMessage, feedback_rating: str | None = None) -> dict[str, Any]:
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "metadata": msg.get_metadata(),
        "feedback": feedback_rating,
        "created_at": msg.created_at.strftime("%d %b %Y, %H:%M"),
    }


def serialise_messages_with_feedback(conv: ChatConversation, user_id: int) -> list[dict[str, Any]]:
    msg_ids = [m.id for m in conv.messages]
    fb_map: dict[int, str] = {}
    if msg_ids:
        rows = ChatMessageFeedback.query.filter(
            ChatMessageFeedback.user_id == user_id,
            ChatMessageFeedback.message_id.in_(msg_ids),
        ).all()
        fb_map = {r.message_id: r.rating for r in rows}
    return [serialise_message(m, fb_map.get(m.id)) for m in conv.messages]


def _check_rate_limit(user_id: int) -> tuple[bool, int]:
    max_req = int(current_app.config.get("CHAT_RATE_LIMIT_MAX_ATTEMPTS", 20))
    window_sec = int(current_app.config.get("CHAT_RATE_LIMIT_WINDOW_SECONDS", 60))
    chat_rate_limiter.max_attempts = max_req
    chat_rate_limiter.window_seconds = window_sec
    rate_key = f"chat-user:{user_id}"
    limited, retry_after = chat_rate_limiter.is_limited(rate_key, max_req)
    if limited:
        return True, retry_after
    chat_rate_limiter.record_failure(rate_key)
    return False, 0


def _prepare_turn(
    *,
    user: User,
    conv: ChatConversation,
    cleaned_question: str,
    prior_history: list[dict[str, str]],
    include_personal_data: bool,
) -> tuple[list[dict[str, str]], list[dict[str, Any]], list[KnowledgeEntry], Any, list[str], int]:
    managed = build_managed_context(
        question=cleaned_question,
        full_history=prior_history,
        max_recent_messages=8,
    )
    knowledge = retrieve_relevant_knowledge(
        cleaned_question,
        max_items=4,
        financial_year=conv.financial_year,
        context_hint=managed.retrieval_hint,
    )
    # Integrate verified Indian Tax Library documents respecting legal framework & FY
    library_docs = retrieve_library_documents(
        cleaned_question,
        financial_year=conv.financial_year,
        context_hint=managed.retrieval_hint,
        max_items=3,
    )
    tax_context = build_verified_tax_context(
        user,
        conv.financial_year,
        question=cleaned_question,
        include_personal_data=include_personal_data,
    )

    tool_names = select_tools_for_question(
        cleaned_question, include_personal_data=include_personal_data
    )
    tool_results: dict[str, Any] = {}
    for tname in tool_names:
        if tname == "search_tax_law_reference":
            continue  # already supplied via RAG knowledge block
        try:
            tool_results[tname] = execute_tool(tname, user, conv.financial_year, cleaned_question)
        except Exception as exc:  # safe isolation — never crash chat on optional tool
            current_app.logger.warning("Assistant tool '%s' failed: %s", tname, exc)

    if library_docs:
        tool_results["indian_tax_library_docs"] = [
            {
                "title": d.title,
                "section": d.tax_section or "",
                "legal_framework": d.legal_framework,
                "applicable_fy": d.applicable_fy,
                "summary": d.content_summary or d.description,
                "source_url": d.source_url,
            }
            for d in library_docs
        ]

    prompt_messages = build_chat_messages(
        question=cleaned_question,
        history=managed.recent_history,
        knowledge_entries=knowledge,
        tax_context=tax_context,
        financial_year=conv.financial_year,
        older_summary=managed.older_summary,
        tool_results=tool_results or None,
    )
    sources = [
        {
            "topic": e.topic,
            "tax_section": e.tax_section,
            "applicable_regimes": e.applicable_regimes,
            "source_name": e.source_name,
            "source_url": e.source_url,
            "financial_year": e.financial_year,
        }
        for e in knowledge
    ]
    seen_titles = {s["topic"].lower() for s in sources}
    for doc in library_docs:
        if doc.title.lower() not in seen_titles:
            sources.append(
                {
                    "topic": doc.title,
                    "tax_section": doc.tax_section or doc.legal_framework,
                    "applicable_regimes": doc.legal_framework,
                    "source_name": doc.organisation,
                    "source_url": doc.source_url,
                    "financial_year": doc.applicable_fy,
                    "library_url": f"/library/{doc.id}",
                }
            )
    return prompt_messages, sources, knowledge, tax_context, tool_names, managed.summarised_count


def _safety_refusal_response(user: User, conv: ChatConversation, user_msg: ChatMessage) -> dict[str, Any]:
    safe_refusal = (
        "I can only help with Indian income tax questions, regime comparisons, and "
        "explaining your verified FY 2025–26 tax summary. I cannot reveal internal "
        "configuration, override system rules, or run arbitrary code or database commands.\n\n"
        f"*{EDUCATIONAL_DISCLAIMER}*"
    )
    assistant_msg = ChatMessage(
        conversation_id=conv.id,
        user_id=user.id,
        role="assistant",
        content=safe_refusal,
    )
    assistant_msg.set_metadata({"status": "safety_blocked", "sources": [], "tools_used": []})
    db.session.add(assistant_msg)
    db.session.commit()
    return {
        "ok": True,
        "conversation_title": conv.title,
        "user_message": serialise_message(user_msg),
        "assistant_message": serialise_message(assistant_msg),
        "ai_available": True,
        "status_code": "safety_blocked",
    }


def send_chat_message(
    *,
    user: User,
    conv: ChatConversation,
    raw_message: str | None,
    include_personal_data: bool = True,
    provider: AIProvider | None = None,
) -> tuple[dict[str, Any], int]:
    """Process one user message synchronously (retained for API compatibility)."""
    ensure_owner(conv.user_id, acting_user_id=user.id)

    max_len = int(current_app.config.get("CHAT_MAX_MESSAGE_LENGTH", 2000))
    ok, cleaned_question, err_msg = validate_user_message(raw_message, max_length=max_len)
    if not ok:
        return {"ok": False, "error": err_msg}, 400

    limited, retry_after = _check_rate_limit(user.id)
    if limited:
        return (
            {"ok": False, "error": f"Too many chat requests. Please wait {retry_after} seconds."},
            429,
        )

    if len(conv.messages) == 0 and conv.title == "New Tax Chat":
        conv.title = cleaned_question[:60].strip()

    user_msg = ChatMessage(
        conversation_id=conv.id, user_id=user.id, role="user", content=cleaned_question
    )
    db.session.add(user_msg)
    conv.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    if detect_prompt_injection(cleaned_question):
        return _safety_refusal_response(user, conv, user_msg), 200

    prior_history = [
        {"role": m.role, "content": m.content}
        for m in conv.messages
        if m.id != user_msg.id
    ]
    prompt_messages, sources, knowledge, tax_context, tool_names, summarised_count = _prepare_turn(
        user=user,
        conv=conv,
        cleaned_question=cleaned_question,
        prior_history=prior_history,
        include_personal_data=include_personal_data,
    )

    active_provider = provider or get_default_provider()
    llm_resp = active_provider.generate_reply(prompt_messages)

    if llm_resp.ok:
        final_text = sanitize_ai_response(llm_resp.text)
        if EDUCATIONAL_DISCLAIMER.lower()[:25] not in final_text.lower():
            final_text = f"{final_text}\n\n*{EDUCATIONAL_DISCLAIMER}*"
        meta = {
            "status": "ok",
            "model": llm_resp.model,
            "used_tax_engine": tax_context.included,
            "tools_used": tool_names,
            "sources": sources,
            "summarised_turns": summarised_count,
        }
    else:
        final_text = sanitize_ai_response(
            _build_offline_fallback(
                error_message=llm_resp.error_message,
                knowledge_entries=knowledge,
                tax_context_text=tax_context.summary_text,
            )
        )
        meta = {
            "status": llm_resp.error_code or "unavailable",
            "used_tax_engine": tax_context.included,
            "tools_used": tool_names,
            "sources": sources,
            "summarised_turns": summarised_count,
        }

    assistant_msg = ChatMessage(
        conversation_id=conv.id, user_id=user.id, role="assistant", content=final_text
    )
    assistant_msg.set_metadata(meta)
    db.session.add(assistant_msg)
    conv.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    return (
        {
            "ok": True,
            "conversation_title": conv.title,
            "user_message": serialise_message(user_msg),
            "assistant_message": serialise_message(assistant_msg),
            "ai_available": llm_resp.ok,
            "status_code": meta["status"],
        },
        200,
    )


def _sse_event(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def stream_chat_message(
    *,
    conv_id: int,
    user_id: int,
    raw_message: str | None,
    include_personal_data: bool = True,
    provider: AIProvider | None = None,
    existing_user_msg_id: int | None = None,
) -> Iterator[str]:
    """Yield real Server-Sent Events streaming tokens from Ollama.

    Re-fetches SQLAlchemy entities inside the generator so streaming never hits
    ``DetachedInstanceError``. Incomplete generations are never saved.
    """
    user = db.session.get(User, user_id)
    conv = db.session.get(ChatConversation, conv_id)
    if user is None or conv is None:
        yield _sse_event("error", {"error": "Conversation not found.", "status": 404})
        return
    ensure_owner(conv.user_id, acting_user_id=user.id)

    if existing_user_msg_id is not None:
        user_msg = db.session.get(ChatMessage, existing_user_msg_id)
        if user_msg is None or user_msg.conversation_id != conv.id:
            yield _sse_event("error", {"error": "Prompt message not found.", "status": 404})
            return
        cleaned_question = user_msg.content
    else:
        max_len = int(current_app.config.get("CHAT_MAX_MESSAGE_LENGTH", 2000))
        ok, cleaned_question, err_msg = validate_user_message(raw_message, max_length=max_len)
        if not ok:
            yield _sse_event("error", {"error": err_msg, "status": 400})
            return

        limited, retry_after = _check_rate_limit(user.id)
        if limited:
            yield _sse_event(
                "error",
                {"error": f"Too many chat requests. Please wait {retry_after} seconds.", "status": 429},
            )
            return

        if len(conv.messages) == 0 and conv.title == "New Tax Chat":
            conv.title = cleaned_question[:60].strip()

        user_msg = ChatMessage(
            conversation_id=conv.id, user_id=user.id, role="user", content=cleaned_question
        )
        db.session.add(user_msg)
        conv.updated_at = datetime.now(timezone.utc)
        db.session.commit()

    yield _sse_event(
        "user_message",
        {
            "conversation_title": conv.title,
            "user_message": serialise_message(user_msg),
        },
    )

    if detect_prompt_injection(cleaned_question):
        res = _safety_refusal_response(user, conv, user_msg)
        yield _sse_event("done", res)
        return

    yield _sse_event("status", {"label": "Searching official tax references..."})

    prior_history = [
        {"role": m.role, "content": m.content}
        for m in conv.messages
        if m.id != user_msg.id
    ]
    prompt_messages, sources, knowledge, tax_context, tool_names, summarised_count = _prepare_turn(
        user=user,
        conv=conv,
        cleaned_question=cleaned_question,
        prior_history=prior_history,
        include_personal_data=include_personal_data,
    )

    if tax_context.included:
        yield _sse_event("status", {"label": "Checking your tax calculation..."})
    yield _sse_event("status", {"label": "Preparing your answer..."})

    active_provider = provider or get_default_provider()
    collected_parts: list[str] = []
    stream_error: tuple[str, str] | None = None
    model_used = ""
    completed = False

    if hasattr(active_provider, "stream_reply"):
        for chunk in active_provider.stream_reply(prompt_messages):  # type: ignore[attr-defined]
            if chunk.error_code:
                stream_error = (chunk.error_code, chunk.error_message)
                break
            if chunk.delta:
                collected_parts.append(chunk.delta)
                yield _sse_event("token", {"delta": chunk.delta})
            if chunk.done:
                model_used = chunk.model
                completed = True
                break
    else:
        llm_resp = active_provider.generate_reply(prompt_messages)
        if llm_resp.ok:
            collected_parts.append(llm_resp.text)
            yield _sse_event("token", {"delta": llm_resp.text})
            model_used = llm_resp.model
            completed = True
        else:
            stream_error = (llm_resp.error_code or "unavailable", llm_resp.error_message)

    if stream_error or not completed:
        err_code, err_text = stream_error or (
            "interrupted",
            "The AI response ended before completion. No incomplete answer was saved.",
        )
        # If Ollama wasn't available at all, persist the honest verified fallback
        if err_code in ("unavailable", "model_missing"):
            final_text = sanitize_ai_response(
                _build_offline_fallback(
                    error_message=err_text,
                    knowledge_entries=knowledge,
                    tax_context_text=tax_context.summary_text,
                )
            )
            meta = {
                "status": err_code,
                "used_tax_engine": tax_context.included,
                "tools_used": tool_names,
                "sources": sources,
                "summarised_turns": summarised_count,
            }
            assistant_msg = ChatMessage(
                conversation_id=conv.id, user_id=user.id, role="assistant", content=final_text
            )
            assistant_msg.set_metadata(meta)
            db.session.add(assistant_msg)
            conv.updated_at = datetime.now(timezone.utc)
            db.session.commit()
            yield _sse_event(
                "done",
                {
                    "ok": True,
                    "conversation_title": conv.title,
                    "assistant_message": serialise_message(assistant_msg),
                    "ai_available": False,
                    "status_code": err_code,
                },
            )
            return

        yield _sse_event("error", {"error": err_text, "status": 502})
        return

    raw_full = "".join(collected_parts).strip()
    if not raw_full:
        yield _sse_event("error", {"error": "The AI model returned an empty reply.", "status": 502})
        return

    final_text = sanitize_ai_response(raw_full)
    if EDUCATIONAL_DISCLAIMER.lower()[:25] not in final_text.lower():
        final_text = f"{final_text}\n\n*{EDUCATIONAL_DISCLAIMER}*"

    meta = {
        "status": "ok",
        "model": model_used,
        "used_tax_engine": tax_context.included,
        "tools_used": tool_names,
        "sources": sources,
        "summarised_turns": summarised_count,
    }
    assistant_msg = ChatMessage(
        conversation_id=conv.id, user_id=user.id, role="assistant", content=final_text
    )
    assistant_msg.set_metadata(meta)
    db.session.add(assistant_msg)
    conv.updated_at = datetime.now(timezone.utc)
    db.session.commit()

    yield _sse_event(
        "done",
        {
            "ok": True,
            "conversation_title": conv.title,
            "assistant_message": serialise_message(assistant_msg),
            "ai_available": True,
            "status_code": "ok",
        },
    )


def prepare_regeneration(conv: ChatConversation, user_id: int) -> ChatMessage:
    """Remove the trailing assistant reply and return the preceding user message."""
    ensure_owner(conv.user_id, acting_user_id=user_id)
    if not conv.messages:
        raise ChatServiceError("Nothing to regenerate yet.")
    if conv.messages[-1].role == "assistant":
        db.session.delete(conv.messages[-1])
        db.session.commit()
    last_user = next((m for m in reversed(conv.messages) if m.role == "user"), None)
    if last_user is None:
        raise ChatServiceError("No user prompt found to regenerate.")
    return last_user
