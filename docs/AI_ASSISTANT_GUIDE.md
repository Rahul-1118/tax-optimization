# Advanced Conversational AI Tax Assistant — Architecture & Guide

Enhanced existing AI Tax Assistant inside **ArthaLedger** (Python 3.14, Flask, SQLAlchemy/SQLite, local Ollama `qwen2.5:1.5b`). No duplicate chatbot, no paid APIs, no automatic model downloads.

## 1. Architecture

```text
User Browser (chat.html + assistant.js)
   │  POST /assistant/conversations/<id>/stream (SSE + CSRF + AbortController)
   ▼
app/routes/assistant_routes.py
   │  Enforces @active_user_required, ensure_owner(), rate limit
   ▼
app/services/ai/chat_service.py
   ├── context_manager.py  → bounded 8-msg window + rolling summary + follow-up detection
   ├── knowledge_service.py→ TF/IDF lexical RAG over 17 verified FY 2025–26 entries
   ├── tools.py            → 9 allowlisted read-only tools wrapping Phases 3–7 services
   ├── tax_context_service.py → deterministic read-only Phase 4/5 engine bridge
   ├── prompt_builder.py   → hardened system prompt + <untrusted_user_message> delimiters
   ├── safety.py           → prompt-injection block + HTML/secret sanitisation
   └── provider.py         → OllamaProvider.stream_reply() (real NDJSON token streaming)
   ▼
SQLite: chat_conversations, chat_messages, chat_message_feedback
```

## 2. Configuration (`.env`, git-ignored)

```env
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:1.5b
OLLAMA_TIMEOUT_SECONDS=120
CHAT_RATE_LIMIT_MAX_ATTEMPTS=20
CHAT_RATE_LIMIT_WINDOW_SECONDS=60
CHAT_MAX_MESSAGE_LENGTH=2000
```

`load_dotenv(override=False)` runs **before** importing `app.config` in `app/__init__.py`.

## 3. Registered Read-Only Tools (`app/services/ai/tools.py`)

| Tool Name | Personal Data | Reused Service / Source |
| --- | :---: | --- |
| `calculate_tax` | Yes | `build_optimisation_report().baseline` (Phase 4/5) |
| `compare_tax_regimes` | Yes | `build_optimisation_report().baseline` (Phase 4/5) |
| `get_income_summary` | Yes | `build_income_overview()` (Phase 3) |
| `get_deduction_summary` | Yes | `get_user_deduction_summary()` (Phase 5) |
| `get_tax_saving_opportunities` | Yes | `build_optimisation_report()` (Phase 5) |
| `get_tax_calculation_breakdown` | Yes | `build_optimisation_report().baseline` (Phase 4/5) |
| `search_tax_law_reference` | No | `retrieve_relevant_knowledge()` (RAG) |
| `get_tax_calendar` | No | `TAX_CALENDAR_FY2526` |
| `get_tax_report_summary` | Yes | `GeneratedReport` metadata (Phase 7) |

All tools are strictly read-only, scoped to `current_user.id`, and reject unknown names.

## 4. Official Knowledge Base Sources

All 17 structured FY 2025–26 entries link exclusively to official `.gov.in` portals (`incometax.gov.in`, `incometaxindia.gov.in`, `indiabudget.gov.in`, `tdscpc.gov.in`) and cover Income Heads, New/Old Slabs, 87A & Marginal Relief, Surcharge/Cess/288B, Standard Deduction, 80C/80CCE, 80D, 80CCD(1/1B/2), 80E/80G/80U/80DD, 24(b)/House Property, HRA 10(13A), Capital Gains (111A/112A/112/50AA), Other Sources/Agri/80TTA/80TTB, Form 16/26AS/AIS, TDS/Advance Tax/Self-Assessment Tax, and ITR Filing/Notices/Refunds.

## 5. Known Limitations

- Local `qwen2.5:1.5b` (1.5B parameter CPU model) is fast and private, **not** equivalent to frontier cloud models like GPT-4/ChatGPT on highly nuanced legal interpretation.
- Lexical TF/IDF RAG is used offline instead of dense vector embeddings (avoids downloading embedding models automatically); it can be swapped behind `retrieve_relevant_knowledge()`.
- User feedback is stored for evaluation only and is never automatically treated as verified legal truth.
- Curated starter knowledge base covers key FY 2025–26 rules, not the complete Income-tax Act or every CBDT circular.
