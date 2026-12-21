"""RAG + Live Database + OpenRouter LLM Chatbot REST API blueprint."""

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user

from backend.services.chatbot_service import answer_user_query, get_faq_index
from backend.services.config_service import sync_env_to_config

chatbot_bp = Blueprint("chatbot", __name__, url_prefix="/api/chatbot")


@chatbot_bp.get("/status")
def chatbot_status():
    sync_env_to_config()
    idx = get_faq_index()
    has_openrouter = bool(str(current_app.config.get("OPENROUTER_API_KEY", "") or "").strip())
    return jsonify(
        {
            "status": "ready",
            "rag_indexed_faqs": len(idx.chunks),
            "kb_document": "docs/PROJECT_FAQ_KNOWLEDGE_BASE.md",
            "llm_configured": has_openrouter,
            "llm_provider": "openrouter" if has_openrouter else "local-rag-fallback",
            "llm_model": current_app.config.get("OPENROUTER_MODEL", "openai/gpt-4o-mini") if has_openrouter else "bm25-rag-v1",
            "db_connected": True,
            "authenticated": bool(getattr(current_user, "is_authenticated", False)),
        }
    ), 200


@chatbot_bp.get("/faqs")
def list_chatbot_faqs():
    query = str(request.args.get("q") or "").strip()
    idx = get_faq_index()
    items = idx.list_faqs(search=query)
    sections = []
    seen = set()
    for ch in idx.chunks:
        if ch["section"] not in seen:
            seen.add(ch["section"])
            sections.append(ch["section"])
    return jsonify(
        {
            "total": len(items),
            "sections": sections,
            "faqs": items,
        }
    ), 200


@chatbot_bp.post("/ask")
def ask_chatbot():
    sync_env_to_config()
    data = request.get_json(silent=True) or {}
    message = str(data.get("message") or "").strip()
    if not message:
        return jsonify({"error": "message is required."}), 400
    if len(message) > 2000:
        return jsonify({"error": "message is too long (max 2000 characters)."}), 400

    current_page = str(data.get("current_page") or "/").strip()[:200]
    raw_ev_id = data.get("active_event_id")
    active_event_id = None
    if raw_ev_id not in (None, ""):
        try:
            active_event_id = int(raw_ev_id)
        except (TypeError, ValueError):
            active_event_id = None

    raw_history = data.get("history")
    history = raw_history if isinstance(raw_history, list) else []

    # Only pass verified authenticated user for live DB grounding
    user_for_db = (
        current_user
        if getattr(current_user, "is_authenticated", False) and getattr(current_user, "is_verified", False)
        else None
    )

    result = answer_user_query(
        message=message,
        user=user_for_db,
        current_page=current_page,
        active_event_id=active_event_id,
        history=history,
    )
    return jsonify(result), 200
