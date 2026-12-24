"""AI Tax Assistant service package (Enhanced Conversational + RAG + Tools)."""

from __future__ import annotations

from app.services.ai.chat_service import (
    ChatServiceError,
    chat_rate_limiter,
    clear_conversation_messages,
    create_conversation,
    delete_conversation,
    get_conversation_for_user,
    get_default_provider,
    list_user_conversations,
    prepare_regeneration,
    rename_conversation,
    save_message_feedback,
    send_chat_message,
    serialise_messages_with_feedback,
    stream_chat_message,
)
from app.services.ai.knowledge_service import (
    CURATED_KNOWLEDGE_FY2526,
    KnowledgeEntry,
    retrieve_relevant_knowledge,
)
from app.services.ai.provider import (
    AIProvider,
    OllamaProvider,
    ProviderHealth,
    ProviderResponse,
    StreamChunk,
)
from app.services.ai.safety import (
    EDUCATIONAL_DISCLAIMER,
    detect_prompt_injection,
    sanitize_ai_response,
    validate_user_message,
)
from app.services.ai.tools import TOOL_REGISTRY, execute_tool, list_public_tools

__all__ = [
    "AIProvider",
    "OllamaProvider",
    "ProviderHealth",
    "ProviderResponse",
    "StreamChunk",
    "KnowledgeEntry",
    "CURATED_KNOWLEDGE_FY2526",
    "retrieve_relevant_knowledge",
    "EDUCATIONAL_DISCLAIMER",
    "validate_user_message",
    "detect_prompt_injection",
    "sanitize_ai_response",
    "ChatServiceError",
    "chat_rate_limiter",
    "get_default_provider",
    "list_user_conversations",
    "get_conversation_for_user",
    "create_conversation",
    "rename_conversation",
    "clear_conversation_messages",
    "delete_conversation",
    "save_message_feedback",
    "send_chat_message",
    "stream_chat_message",
    "prepare_regeneration",
    "serialise_messages_with_feedback",
    "TOOL_REGISTRY",
    "list_public_tools",
    "execute_tool",
]
