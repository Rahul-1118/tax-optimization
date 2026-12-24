"""Evaluation & security test suite for the upgraded ChatGPT-like AI Tax Assistant."""

from __future__ import annotations

import json
import re
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.extensions import db
from app.models.chat import ChatConversation, ChatMessage, ChatMessageFeedback
from app.models.income import SalaryIncome
from app.services.ai import (
    CURATED_KNOWLEDGE_FY2526,
    StreamChunk,
    execute_tool,
    list_public_tools,
    retrieve_relevant_knowledge,
)
from app.services.ai.context_manager import build_managed_context, is_followup_question
from app.services.ai.tools import select_tools_for_question
from app.services.auth_service import register_user

_META_CSRF_RE = re.compile(r'name="csrf-token"\s+content="([^"]+)"')


def _login_user(app: Flask, client: FlaskClient, email: str = "adv@example.com") -> int:
    with app.app_context():
        user = register_user(full_name="Adv Tester", email=email, password="Str0ng!Pass#2026")
        user.date_of_birth = date(1992, 5, 1)
        user.residential_status = "resident"
        user.employment_type = "salaried"
        db.session.commit()
        uid = user.id
    html = client.get("/auth/login").get_data(as_text=True)
    tok = _META_CSRF_RE.search(html).group(1)
    client.post("/auth/login", data={"csrf_token": tok, "email": email, "password": "Str0ng!Pass#2026"})
    return uid


def _csrf(client: FlaskClient) -> str:
    html = client.get("/assistant/").get_data(as_text=True)
    return _META_CSRF_RE.search(html).group(1)


class _FakeStreamProvider:
    def __init__(self, chunks: list[StreamChunk]) -> None:
        self._chunks = chunks

    def check_health(self):  # type: ignore[no-untyped-def]
        from app.services.ai.provider import ProviderHealth
        return ProviderHealth(True, True, None, "Ready")

    def stream_reply(self, _messages):  # type: ignore[no-untyped-def]
        for ch in self._chunks:
            yield ch


# ---------------------------------------------------------------------------
# 1. Knowledge Base & Follow-Up RAG Retrieval
# ---------------------------------------------------------------------------


def test_knowledge_base_covers_form16_ais_tds_advance_tax_itr() -> None:
    assert len(CURATED_KNOWLEDGE_FY2526) >= 15
    for entry in CURATED_KNOWLEDGE_FY2526:
        assert entry.source_url.startswith("https://")
        assert ".gov.in" in entry.source_url
        assert entry.financial_year == "2025-26"

    f16 = retrieve_relevant_knowledge("What is Form 16 and AIS?")
    assert any("Form 16" in e.topic for e in f16)

    adv = retrieve_relevant_knowledge("When are advance tax instalments due?")
    assert any("Advance Tax" in e.topic for e in adv)

    itr = retrieve_relevant_knowledge("Which ITR form for capital gains and refund?")
    assert any("ITR" in e.topic for e in itr)


def test_followup_detection_and_rag_context_carryover() -> None:
    assert is_followup_question("Give me an example.") is True
    assert is_followup_question("What if I invest ₹1 lakh?") is True

    history = [
        {"role": "user", "content": "What is Section 80C?"},
        {"role": "assistant", "content": "Section 80C allows up to ₹1,50,000 under the Old Regime."},
    ]
    ctx = build_managed_context(question="Give me an example.", full_history=history)
    assert "80C" in ctx.retrieval_hint

    entries = retrieve_relevant_knowledge("Give me an example.", context_hint=ctx.retrieval_hint)
    assert any("80C" in e.topic for e in entries)


def test_long_conversation_rolling_summary_bounds_window() -> None:
    history = []
    for i in range(14):
        history.append({"role": "user", "content": f"Tax topic question number {i}"})
        history.append({"role": "assistant", "content": f"Answer {i}"})

    ctx = build_managed_context(question="What about now?", full_history=history, max_recent_messages=8)
    assert len(ctx.recent_history) == 8
    assert ctx.summarised_count == 20
    assert "Earlier topics discussed" in ctx.older_summary


# ---------------------------------------------------------------------------
# 2. Controlled Read-Only Tool Registry
# ---------------------------------------------------------------------------


def test_read_only_tools_and_disallowed_tool_rejection(app: Flask) -> None:
    catalog = list_public_tools()
    names = {t["name"] for t in catalog}
    assert {
        "calculate_tax",
        "compare_tax_regimes",
        "get_income_summary",
        "get_deduction_summary",
        "get_tax_saving_opportunities",
        "get_tax_calculation_breakdown",
        "search_tax_law_reference",
        "get_tax_calendar",
        "get_tax_report_summary",
    }.issubset(names)
    assert all(t["mode"] == "read_only" for t in catalog)

    with app.app_context():
        user = register_user(full_name="Tool User", email="tools@example.com", password="Str0ng!Pass#2026")
        user.date_of_birth = date(1990, 1, 1)
        db.session.add(SalaryIncome(user_id=user.id, financial_year="2025-26", basic_salary=Decimal("1275000.00")))
        db.session.commit()

        calc = execute_tool("calculate_tax", user, "2025-26", "calculate my tax")
        assert Decimal(calc["new_final_tax"]) == Decimal("0.00")

        inc = execute_tool("get_income_summary", user, "2025-26", "my income")
        assert Decimal(inc["salary_total"]) == Decimal("1275000.00")

        cal = execute_tool("get_tax_calendar", user, "2025-26", "deadlines")
        assert len(cal["deadlines"]) >= 4

        with pytest.raises(ValueError, match="disallowed"):
            execute_tool("run_shell_command", user, "2025-26", "rm -rf /")

    assert "calculate_tax" in select_tools_for_question("Calculate my tax", include_personal_data=True)
    assert "calculate_tax" not in select_tools_for_question("Calculate my tax", include_personal_data=False)


# ---------------------------------------------------------------------------
# 3. SSE Streaming, Regenerate, Search, Clear, Feedback & Cross-User Security
# ---------------------------------------------------------------------------


def test_streaming_search_clear_regenerate_feedback_and_welcome_ui(
    app: Flask, client: FlaskClient
) -> None:
    _login_user(app, client, "stream@example.com")
    tok = _csrf(client)

    # Welcome screen displays required copy
    home_html = client.get("/assistant/").get_data(as_text=True)
    assert "Your Personal AI Tax Assistant" in home_html
    assert "Understand Indian income tax, calculate your tax, explore deductions and make" in home_html

    # Tools catalog endpoint
    tools_resp = client.get("/assistant/tools")
    assert tools_resp.status_code == 200
    assert len(tools_resp.get_json()["tools"]) == 9

    # Create conversation
    c_resp = client.post(
        "/assistant/conversations",
        json={"financial_year": "2025-26"},
        headers={"X-CSRFToken": tok},
    )
    assert c_resp.status_code == 201
    cid = c_resp.get_json()["conversation"]["id"]

    # Stream real SSE token chunks
    fake = _FakeStreamProvider([
        StreamChunk(delta="**Section 80C** "),
        StreamChunk(delta="allows up to ₹1,50,000."),
        StreamChunk(done=True, model="qwen2.5:1.5b"),
    ])
    with patch("app.services.ai.chat_service.get_default_provider", return_value=fake):
        s_resp = client.post(
            f"/assistant/conversations/{cid}/stream",
            json={"message": "Explain Section 80C", "include_personal_data": False},
            headers={"X-CSRFToken": tok},
        )
        sse_body = s_resp.get_data(as_text=True)
    assert s_resp.status_code == 200
    assert "text/event-stream" in s_resp.content_type
    assert "event: user_message" in sse_body
    assert "event: token" in sse_body
    assert "event: done" in sse_body
    assert "Section 80C" in sse_body

    # Grab saved assistant message ID
    with app.app_context():
        msgs = ChatMessage.query.filter_by(conversation_id=cid).order_by(ChatMessage.id.asc()).all()
        assert len(msgs) == 2
        asst_id = msgs[-1].id

    # Record feedback
    fb_resp = client.post(
        f"/assistant/messages/{asst_id}/feedback",
        json={"rating": "helpful", "comment": "Very clear example"},
        headers={"X-CSRFToken": tok},
    )
    assert fb_resp.status_code == 200
    assert fb_resp.get_json()["feedback"]["rating"] == "helpful"

    with app.app_context():
        assert ChatMessageFeedback.query.filter_by(message_id=asst_id).count() == 1

    # Search conversation history
    srch = client.get("/assistant/conversations?q=80C")
    assert srch.status_code == 200
    assert any(c["id"] == cid for c in srch.get_json()["conversations"])

    srch_miss = client.get("/assistant/conversations?q=nonexistent_xyz_term")
    assert srch_miss.get_json()["conversations"] == []

    # Regenerate last assistant message via SSE
    fake2 = _FakeStreamProvider([
        StreamChunk(delta="Regenerated 80C reply."),
        StreamChunk(done=True, model="qwen2.5:1.5b"),
    ])
    with patch("app.services.ai.chat_service.get_default_provider", return_value=fake2):
        r_resp = client.post(
            f"/assistant/conversations/{cid}/regenerate",
            json={"include_personal_data": False},
            headers={"X-CSRFToken": tok},
        )
        regen_body = r_resp.get_data(as_text=True)
    assert r_resp.status_code == 200
    assert "Regenerated 80C reply." in regen_body

    # Clear conversation
    clr = client.post(f"/assistant/conversations/{cid}/clear", headers={"X-CSRFToken": tok})
    assert clr.status_code == 200
    with app.app_context():
        assert ChatMessage.query.filter_by(conversation_id=cid).count() == 0
        assert db.session.get(ChatConversation, cid) is not None


def test_cross_user_feedback_and_stream_isolation(app: Flask) -> None:
    c1 = app.test_client()
    c2 = app.test_client()
    _login_user(app, c1, "alice_adv@example.com")
    _login_user(app, c2, "bob_adv@example.com")
    t1 = _csrf(c1)
    t2 = _csrf(c2)

    cid = c1.post("/assistant/conversations", json={}, headers={"X-CSRFToken": t1}).get_json()["conversation"]["id"]
    with app.app_context():
        m = ChatMessage(
            conversation_id=cid,
            user_id=db.session.get(ChatConversation, cid).user_id,
            role="assistant",
            content="Private reply",
        )
        db.session.add(m)
        db.session.commit()
        mid = m.id

    # Bob cannot stream, clear, regenerate, or rate Alice's conversation/message
    assert c2.post(f"/assistant/conversations/{cid}/stream", json={"message": "hi"}, headers={"X-CSRFToken": t2}).status_code == 403
    assert c2.post(f"/assistant/conversations/{cid}/clear", headers={"X-CSRFToken": t2}).status_code == 403
    assert c2.post(f"/assistant/conversations/{cid}/regenerate", json={}, headers={"X-CSRFToken": t2}).status_code == 403
    assert c2.post(f"/assistant/messages/{mid}/feedback", json={"rating": "helpful"}, headers={"X-CSRFToken": t2}).status_code == 403
    # Bob's search must not leak Alice's thread
    assert c2.get("/assistant/conversations?q=Private").get_json()["conversations"] == []


def test_incomplete_stream_not_saved_as_completed(app: Flask, client: FlaskClient) -> None:
    _login_user(app, client, "timeout@example.com")
    tok = _csrf(client)
    cid = client.post("/assistant/conversations", json={}, headers={"X-CSRFToken": tok}).get_json()["conversation"]["id"]

    broken = _FakeStreamProvider([
        StreamChunk(delta="Partial answer..."),
        StreamChunk(done=True, error_code="timeout", error_message="Model timed out."),
    ])
    with patch("app.services.ai.chat_service.get_default_provider", return_value=broken):
        resp = client.post(
            f"/assistant/conversations/{cid}/stream",
            json={"message": "Explain capital gains", "include_personal_data": False},
            headers={"X-CSRFToken": tok},
        )
        broken_body = resp.get_data(as_text=True)
    assert "event: error" in broken_body
    with app.app_context():
        # Only the user's message is saved — no partial assistant reply persisted!
        msgs = ChatMessage.query.filter_by(conversation_id=cid).all()
        assert len(msgs) == 1
        assert msgs[0].role == "user"
