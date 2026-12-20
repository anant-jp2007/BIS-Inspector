"""Live chat, retrieval context, and session persistence."""

from datetime import timedelta
from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from typing import Optional
import asyncio
import re
import uuid

if "." in __package__:
    from ..llm.prompts import SYSTEM_CHAT
    from ..runtime import log, settings
    from ..schemas.requests import ChatReq
    from ..services.accounts import _now, current_user_optional, log_activity, mdb
    from ..services.catalogue import _standard_lookup, _std_info
    from ..services.chat import _format_context, _retrieve_chat_context
    from ..services.llm import _call_llm, _llm_available, _llm_text
    from ..services.search import _detect_is, _evidence, _log_search, _recommend_core
    from ..services.utils import _detect_lang, _lang
else:
    from llm.prompts import SYSTEM_CHAT
    from runtime import log, settings
    from schemas.requests import ChatReq
    from services.accounts import _now, current_user_optional, log_activity, mdb
    from services.catalogue import _standard_lookup, _std_info
    from services.chat import _format_context, _retrieve_chat_context
    from services.llm import _call_llm, _llm_available, _llm_text
    from services.search import _detect_is, _evidence, _log_search, _recommend_core
    from services.utils import _detect_lang, _lang


router = APIRouter()


def _session_for(user: dict, session_id: Optional[str], first_message: str, language: str) -> str:
    db = mdb()
    if session_id and db.chat_sessions.find_one({"_id": session_id, "user_id": user["_id"]}):
        return session_id
    sid = uuid.uuid4().hex[:16]
    title = re.sub(r"\s+", " ", first_message).strip()[:70]
    db.chat_sessions.insert_one({"_id": sid, "user_id": user["_id"], "title": title or "New chat",
                                 "language": language, "created_at": _now(), "updated_at": _now(),
                                 "message_count": 0})
    log_activity(user, "chat", f"Started chat: {title}", sid)
    return sid


@router.post("/chat")
async def chat(req: ChatReq, user: Optional[dict] = Depends(current_user_optional)):
    messages = req.messages[-settings.CHAT_MAX_HISTORY:]
    user_message = next((m.content for m in reversed(messages) if m.role == "user"), "")
    if not user_message.strip():
        raise HTTPException(400, "A user message is required.")
    if (req.language or "auto") == "auto":
        req.language = _detect_lang(user_message)

    detected, not_found = _detect_is(user_message)
    selected = [x for x in ((_standard_lookup(s) or None) for s in req.selected_standards[:8]) if x]
    # Basket standards are only used as retrieval focus when the user refers to them.
    refers_to_basket = re.search(r"\b(these|this|selected|basket|above|them|those|it)\b|इन|ये|उन", user_message, re.I)
    focus = detected or (selected if refers_to_basket else [])

    notices = []
    for sid in detected:
        info = _std_info(sid)
        if not info["indexed"]:
            notices.append({"is_number": sid, "title": info.get("title", ""), "status": "catalogue_only",
                            "message": "Listed in the BIS catalogue; the detailed indexed document is not available yet."})
    for n in not_found:
        notices.append({"is_number": n, "status": "not_found", "message": "Not found in the BIS catalogue loaded in this system."})

    rec = await _recommend_core(user_message, req.language, 6)
    recommendations = rec["recommendations"]
    context_hits = await asyncio.to_thread(_retrieve_chat_context, rec.get("query_en") or user_message, focus)

    catalogue_lines = []
    for r in recommendations:
        catalogue_lines.append(f"- {r['is_number']} | {r['title']} | {r['type_label']} | "
                               f"{'INDEXED' if r['indexed'] else 'CATALOGUE ONLY'}")
    for n in notices:
        catalogue_lines.append(f"- {n['is_number']} | {n.get('title','')} | "
                               f"{'CATALOGUE ONLY' if n['status']=='catalogue_only' else 'NOT IN CATALOGUE'}")

    answer, provider, model, warning = "", None, None, rec.get("warning")
    if _llm_available():
        system = (SYSTEM_CHAT.replace("{language}", _lang(req.language))
                  + ("\nStandards already in the user's tender basket (mention them only if relevant to this question): "
                     + ", ".join(selected) if selected else "")
                  + "\n\nRecommended / referenced standards (shown to user as cards):\n" + ("\n".join(catalogue_lines) or "none")
                  + "\n\nRetrieved evidence:\n" + _format_context(context_hits))
        history = [{"role": m.role, "content": m.content} for m in messages if m.role in {"user", "assistant"}]
        lang_rule = [] if req.language == "en" else [{"role": "system", "content":
                     f"Reply entirely in {_lang(req.language)} (use {_lang(req.language)} script for all prose and table text); "
                     "keep only IS numbers, units and standard titles in Latin script."}]
        try:
            response, provider, model = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": system}] + history + lang_rule, 2200, settings.TENDER_LLM_TIMEOUT_S)
            answer = _llm_text(response)
        except Exception as exc:
            warning = f"Model response unavailable: {exc}"
    if not answer:
        if recommendations:
            answer = "These standards match your requirement:\n\n" + "\n".join(
                f"- **{x['is_number']}** — {x['title']}" for x in recommendations)
        else:
            answer = "I could not find a supported answer in the current BIS index. Try an IS number or a more specific product description."

    relevant = {r["is_number"] for r in recommendations} | set(focus)
    citations = [_evidence(h) | {"standard_id": h["standard_id"]} for h in context_hits
                 if h["standard_id"] in relevant][:8]
    session_id = None
    if user:
        try:
            session_id = _session_for(user, req.session_id, user_message, req.language)
            db = mdb()
            db.messages.insert_many([
                {"session_id": session_id, "user_id": user["_id"], "role": "user", "content": user_message,
                 "created_at": _now()},
                {"session_id": session_id, "user_id": user["_id"], "role": "assistant", "content": answer,
                 "recommendations": recommendations, "citations": citations, "notices": notices,
                 "created_at": _now() + timedelta(milliseconds=1)},
            ])
            db.chat_sessions.update_one({"_id": session_id}, {"$set": {"updated_at": _now(), "language": req.language},
                                                              "$inc": {"message_count": 2}})
        except Exception as exc:
            log.warning("chat persistence failed: %s", getattr(exc, "detail", exc))
        _log_search(user, user_message, "chat", [x["is_number"] for x in recommendations])

    return {"answer": answer, "recommendations": recommendations, "citations": citations, "notices": notices,
            "selected_standards": selected, "session_id": session_id, "language": req.language,
            "provider": provider, "model": model, "warning": warning}
