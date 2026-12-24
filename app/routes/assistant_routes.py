"""Authenticated AI Tax Assistant routes (ChatGPT-like streaming, RAG, tools & feedback)."""

from __future__ import annotations

from flask import (
    Blueprint,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    stream_with_context,
    url_for,
)
from flask_login import current_user

from app.services.ai import (
    EDUCATIONAL_DISCLAIMER,
    ChatServiceError,
    clear_conversation_messages,
    create_conversation,
    delete_conversation,
    get_conversation_for_user,
    get_default_provider,
    list_public_tools,
    list_user_conversations,
    prepare_regeneration,
    rename_conversation,
    save_message_feedback,
    send_chat_message,
    serialise_messages_with_feedback,
    stream_chat_message,
)
from app.services.authorization import active_user_required, reject_tampered_user_id
from app.utils.financial_year import DEFAULT_FINANCIAL_YEAR, is_valid_fy

assistant_bp = Blueprint("assistant", __name__, url_prefix="/assistant")

SUGGESTED_QUESTIONS = (
    "Explain Indian income tax from the beginning.",
    "What are the old and new tax regimes?",
    "Explain Section 80C with examples.",
    "Calculate my income tax.",
    "How can I save tax legally?",
    "Explain Form 16.",
    "What is the difference between gross income and taxable income?",
    "Explain capital gains tax.",
)


@assistant_bp.route("/", methods=["GET"])
@active_user_required
def chat_home():
    """Render the ChatGPT-like AI Tax Assistant workspace (text + voice + streaming)."""
    reject_tampered_user_id(request.args.get("user_id"))
    conversations = list_user_conversations(current_user.id)
    active_conv = None

    conv_id_arg = request.args.get("conversation_id", type=int)
    if conv_id_arg:
        active_conv = get_conversation_for_user(conv_id_arg, current_user.id)
    elif conversations:
        active_conv = conversations[0]

    health = get_default_provider().check_health()
    return render_template(
        "assistant/chat.html",
        conversations=conversations,
        active_conversation=active_conv,
        messages=serialise_messages_with_feedback(active_conv, current_user.id) if active_conv else [],
        suggested_questions=SUGGESTED_QUESTIONS,
        ai_health=health,
        available_tools=list_public_tools(),
        disclaimer=EDUCATIONAL_DISCLAIMER,
        default_fy=DEFAULT_FINANCIAL_YEAR,
    )


@assistant_bp.route("/status", methods=["GET"])
@active_user_required
def status():
    """Return safe, non-sensitive Ollama health status."""
    health = get_default_provider().check_health()
    return jsonify(
        {
            "available": health.available,
            "model_ready": health.model_ready,
            "error_code": health.error_code,
            "message": health.message,
        }
    )


@assistant_bp.route("/tools", methods=["GET"])
@active_user_required
def tools_catalog():
    """Return safe catalog of read-only assistant tools."""
    return jsonify({"ok": True, "tools": list_public_tools()})


@assistant_bp.route("/conversations", methods=["GET"])
@active_user_required
def search_conversations():
    """Search user-owned conversations by title or message content."""
    q = (request.args.get("q") or "").strip()
    convs = list_user_conversations(current_user.id, search_query=q)
    return jsonify(
        {
            "ok": True,
            "conversations": [
                {
                    "id": c.id,
                    "title": c.title,
                    "financial_year": c.financial_year,
                    "updated_at": c.updated_at.strftime("%d %b %Y, %H:%M"),
                }
                for c in convs
            ],
        }
    )


@assistant_bp.route("/conversations", methods=["POST"])
@active_user_required
def new_conversation():
    """Create a new user-owned conversation."""
    payload = request.get_json(silent=True) or {}
    fy = str(payload.get("financial_year") or DEFAULT_FINANCIAL_YEAR).strip()
    if not is_valid_fy(fy):
        fy = DEFAULT_FINANCIAL_YEAR
    title = str(payload.get("title") or "New Tax Chat").strip()

    try:
        conv = create_conversation(current_user.id, title=title, financial_year=fy)
    except ChatServiceError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500

    return (
        jsonify(
            {
                "ok": True,
                "conversation": {
                    "id": conv.id,
                    "title": conv.title,
                    "financial_year": conv.financial_year,
                    "updated_at": conv.updated_at.strftime("%d %b %Y, %H:%M"),
                },
            }
        ),
        201,
    )


@assistant_bp.route("/conversations/<int:conv_id>", methods=["GET"])
@active_user_required
def get_conversation(conv_id: int):
    """Fetch a single user-owned conversation and its messages + feedback."""
    conv = get_conversation_for_user(conv_id, current_user.id)
    return jsonify(
        {
            "ok": True,
            "conversation": {
                "id": conv.id,
                "title": conv.title,
                "financial_year": conv.financial_year,
                "updated_at": conv.updated_at.strftime("%d %b %Y, %H:%M"),
            },
            "messages": serialise_messages_with_feedback(conv, current_user.id),
        }
    )


@assistant_bp.route("/conversations/<int:conv_id>/rename", methods=["POST"])
@active_user_required
def rename_conversation_route(conv_id: int):
    conv = get_conversation_for_user(conv_id, current_user.id)
    payload = request.get_json(silent=True) or {}
    new_title = str(payload.get("title") or "")
    try:
        updated = rename_conversation(conv, current_user.id, new_title)
    except ChatServiceError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "title": updated.title})


@assistant_bp.route("/conversations/<int:conv_id>/clear", methods=["POST"])
@active_user_required
def clear_conversation_route(conv_id: int):
    """Clear all messages in a conversation while keeping the thread."""
    conv = get_conversation_for_user(conv_id, current_user.id)
    try:
        clear_conversation_messages(conv, current_user.id)
    except ChatServiceError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    return jsonify({"ok": True, "title": conv.title})


@assistant_bp.route("/conversations/<int:conv_id>/delete", methods=["POST"])
@active_user_required
def delete_conversation_route(conv_id: int):
    conv = get_conversation_for_user(conv_id, current_user.id)
    delete_conversation(conv, current_user.id)
    if request.is_json:
        return jsonify({"ok": True})
    return redirect(url_for("assistant.chat_home"))


@assistant_bp.route("/conversations/<int:conv_id>/messages", methods=["POST"])
@active_user_required
def post_message(conv_id: int):
    """Synchronous message endpoint (kept for API compatibility & tests)."""
    conv = get_conversation_for_user(conv_id, current_user.id)
    payload = request.get_json(silent=True) or {}
    raw_message = payload.get("message")
    include_personal = bool(payload.get("include_personal_data", True))

    result, status_code = send_chat_message(
        user=current_user,
        conv=conv,
        raw_message=raw_message,
        include_personal_data=include_personal,
    )
    return jsonify(result), status_code


@assistant_bp.route("/conversations/<int:conv_id>/stream", methods=["POST"])
@active_user_required
def stream_message(conv_id: int):
    """Server-Sent Events endpoint streaming real Ollama tokens progressively."""
    conv = get_conversation_for_user(conv_id, current_user.id)
    payload = request.get_json(silent=True) or {}
    raw_message = payload.get("message")
    include_personal = bool(payload.get("include_personal_data", True))

    generator = stream_chat_message(
        conv_id=conv.id,
        user_id=current_user.id,
        raw_message=raw_message,
        include_personal_data=include_personal,
    )
    return Response(
        stream_with_context(generator),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, private",
            "X-Accel-Buffering": "no",
        },
    )


@assistant_bp.route("/conversations/<int:conv_id>/regenerate", methods=["POST"])
@active_user_required
def regenerate_message(conv_id: int):
    """Regenerate the last assistant reply via live SSE streaming."""
    conv = get_conversation_for_user(conv_id, current_user.id)
    payload = request.get_json(silent=True) or {}
    include_personal = bool(payload.get("include_personal_data", True))

    try:
        last_user_msg = prepare_regeneration(conv, current_user.id)
    except ChatServiceError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    generator = stream_chat_message(
        conv_id=conv.id,
        user_id=current_user.id,
        raw_message=None,
        include_personal_data=include_personal,
        existing_user_msg_id=last_user_msg.id,
    )
    return Response(
        stream_with_context(generator),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, private",
            "X-Accel-Buffering": "no",
        },
    )


@assistant_bp.route("/messages/<int:msg_id>/feedback", methods=["POST"])
@active_user_required
def message_feedback(msg_id: int):
    """Save user feedback (helpful / not_helpful / incorrect_tax) on a reply."""
    payload = request.get_json(silent=True) or {}
    rating = str(payload.get("rating") or "")
    comment = payload.get("comment")
    try:
        saved = save_message_feedback(
            user_id=current_user.id,
            message_id=msg_id,
            rating=rating,
            comment=str(comment) if comment is not None else None,
        )
    except ChatServiceError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "feedback": saved})
