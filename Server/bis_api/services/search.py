"""Query preparation, evidence formatting, and recommendation ranking."""

from typing import Optional
import asyncio
import json

if "." in __package__:
    from ..domain.standards import (
        IS_REGEX,
        IS_REGEX_STRICT,
        _base_is,
        _compact_is,
        _year_of,
        normalize_is,
    )
    from ..llm.prompts import RECO_PROMPT, TRANSLATE_PROMPT
    from ..runtime import log
    from ..services.accounts import _mongo_try, _now
    from ..services.catalogue import (
        _catalogue_search,
        _load_catalogue,
        _qdrant_sid,
        _standard_lookup,
        _std_info,
    )
    from ..services.llm import _call_llm, _llm_available, _llm_text
    from ..services.retrieval import _enrich_candidates, _hybrid_search, _qdrant_hits_to_dict
    from ..services.utils import _detect_lang, _extract_json, _lang
else:
    from domain.standards import (
        IS_REGEX,
        IS_REGEX_STRICT,
        _base_is,
        _compact_is,
        _year_of,
        normalize_is,
    )
    from llm.prompts import RECO_PROMPT, TRANSLATE_PROMPT
    from runtime import log
    from services.accounts import _mongo_try, _now
    from services.catalogue import (
        _catalogue_search,
        _load_catalogue,
        _qdrant_sid,
        _standard_lookup,
        _std_info,
    )
    from services.llm import _call_llm, _llm_available, _llm_text
    from services.retrieval import _enrich_candidates, _hybrid_search, _qdrant_hits_to_dict
    from services.utils import _detect_lang, _extract_json, _lang


def _evidence(hit: dict) -> dict:
    section = " ".join(x for x in [hit.get("heading_number") or "", hit.get("heading_title") or ""] if x).strip()
    pages = hit.get("page_numbers")
    if isinstance(pages, int):
        pages = [pages]
    fallback = "Table" if hit.get("kind") == "table" else "Document"
    return {"section": section or (" > ".join(hit.get("hierarchy_path") or []) or fallback),
            "pages": pages or [], "snippet": (hit.get("snippet") or "")[:420],
            "chunk_id": hit.get("chunk_id"), "kind": hit.get("kind")}


def _detect_is(text: str, strict: bool = False) -> tuple[list[str], list[str]]:
    """Return (resolved catalogue ids, normalized strings that were not found)."""
    rx = IS_REGEX_STRICT if strict else IS_REGEX
    found, missing = [], []
    for m in rx.finditer(text or ""):
        sid = _standard_lookup(m.group(0))
        if sid:
            if sid not in found:
                found.append(sid)
        else:
            n = normalize_is(m.group(0))
            if n not in missing:
                missing.append(n)
    return found, missing


def _log_search(user: Optional[dict], query: str, kind: str, top: list[str]):
    if not user:
        return
    _mongo_try(lambda db: db.searches.insert_one({
        "user_id": user["_id"], "query": query[:300], "kind": kind, "top": top[:5], "created_at": _now()}))


async def _english_query(text: str) -> Optional[str]:
    """Translate non-English queries for keyword/BM25 retrieval (dense model is multilingual anyway)."""
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    if non_ascii < 3 or not _llm_available():
        return None
    try:
        response, _, _ = await asyncio.to_thread(
            _call_llm, [{"role": "system", "content": TRANSLATE_PROMPT}, {"role": "user", "content": text}], 200, 30)
        out = _llm_text(response)
        return out[:500] or None
    except Exception as exc:
        log.warning("query translation failed: %s", exc)
        return None


def _rank_confidence(i: int, n: int) -> float:
    return round(max(0.35, 0.92 - 0.07 * i), 2)


async def _recommend_core(description: str, language: str = "en", top_k: int = 6) -> dict:
    text = description.strip()
    if language == "auto":
        language = _detect_lang(text)
    english = await _english_query(text)
    query = english or text
    exact, not_found = _detect_is(text)
    warning = None

    cands: dict[str, dict] = {}
    for sid in exact:
        cands[sid] = {"is_number": sid, "score": 1.0, "source": "exact", "matched_section": "", "snippet": "", "evidence": []}
        qid = _qdrant_sid(sid)
        if qid:
            scoped = IS_REGEX.sub(" ", query).strip(" ,;:-")
            if len(scoped) < 12:
                scoped = f"scope {(_std_info(sid).get('title') or '')} {scoped}"
            try:
                res = await asyncio.to_thread(_hybrid_search, scoped, 3, qid)
                for h in _qdrant_hits_to_dict(res.points):
                    cands[sid]["evidence"].append(_evidence(h))
            except Exception as exc:
                warning = f"Content search unavailable: {exc}"

    try:
        res = await asyncio.to_thread(_hybrid_search, query, 40)
        rag = _qdrant_hits_to_dict(res.points)
    except Exception as exc:
        rag = []
        warning = f"Content search unavailable: {exc}"
    rag_ids: list[str] = []
    for h in rag:
        sid = h["standard_id"]
        if not sid:
            continue
        if sid not in cands:
            cands[sid] = {"is_number": sid, "score": h["score"], "source": "content",
                          "matched_section": _evidence(h)["section"], "snippet": h.get("snippet", ""), "evidence": []}
            rag_ids.append(sid)
        if len(cands[sid]["evidence"]) < 2:
            cands[sid]["evidence"].append(_evidence(h))
    rag_ids = rag_ids[:14]
    cat_ids = []
    for c in _catalogue_search(query, 10):
        sid = c["standard_id"]
        if sid not in cands:
            cands[sid] = {"is_number": sid, "score": c["score"], "source": "catalogue",
                          "matched_section": "", "snippet": "", "evidence": []}
            cat_ids.append(sid)
    ordered = exact + rag_ids + cat_ids[:8]
    # Keep only the latest edition of each IS number unless the user named an older one.
    latest_by_base: dict[str, str] = {}
    for sid in ordered:
        b = _compact_is(_base_is(sid))
        cur = latest_by_base.get(b)
        if cur is None or (cur not in exact and (sid in exact or (_year_of(sid) or 0) > (_year_of(cur) or 0))):
            latest_by_base[b] = sid
    ordered = [sid for sid in ordered if latest_by_base.get(_compact_is(_base_is(sid))) == sid]
    pool = [cands[s] for s in ordered]
    info = _load_catalogue()["info"]

    picked: list[dict] = []
    provider = model = None
    if _llm_available() and pool:
        block = [{
            "is_number": c["is_number"],
            "title": (info.get(c["is_number"]) or {}).get("title", ""),
            "type": (info.get(c["is_number"]) or {}).get("type_label", ""),
            "source": {"exact": "IS number named by user", "content": "matched indexed full text",
                       "catalogue": "catalogue title match (full text not indexed)"}[c["source"]],
            "matched_section": c["matched_section"],
            "excerpt": c["snippet"][:350],
        } for c in pool]
        messages = [
            {"role": "system", "content": RECO_PROMPT.format(language=_lang(language))},
            {"role": "user", "content": "Requirement:\n" + text + (f"\n(English: {english})" if english else "")
             + "\n\nCandidates:\n" + json.dumps(block, ensure_ascii=False)},
        ]
        try:
            response, provider, model = await asyncio.to_thread(_call_llm, messages, 2000, 90, True)
            parsed = _extract_json(_llm_text(response))
            by_compact = {_compact_is(c["is_number"]): c for c in pool}
            for i, item in enumerate(parsed.get("recommendations", [])):
                c = by_compact.get(_compact_is(str(item.get("is_number", ""))))
                if not c or any(p["is_number"] == c["is_number"] for p in picked):
                    continue
                try:
                    conf = float(item.get("confidence"))
                except Exception:
                    conf = _rank_confidence(i, len(pool))
                picked.append(c | {"confidence": round(min(max(conf, 0.0), 1.0), 2),
                                   "reason": item.get("reason") or "",
                                   "matches": [str(x)[:40] for x in (item.get("matches") or [])][:4],
                                   "matched_section": item.get("matched_section") or c["matched_section"]})
        except Exception as exc:
            log.warning("recommendation LLM failed: %s", exc)
            warning = "AI ranking unavailable; showing retrieval-ranked results."
    if not picked and pool:
        fallback = [c for c in pool if c["source"] != "catalogue"] or pool
        picked = [c | {"confidence": _rank_confidence(i, len(fallback)),
                       "reason": "Named directly in your query." if c["source"] == "exact"
                       else ("Top match from hybrid semantic + keyword retrieval." if c["source"] == "content"
                             else "Catalogue title matches your requirement.")}
                  for i, c in enumerate(fallback)]
    for sid in reversed(exact):  # IS numbers the user typed are always shown first
        if not any(p["is_number"] == sid for p in picked):
            picked.insert(0, cands[sid] | {"confidence": 1.0, "reason": "Named directly in your query."})

    recs = await asyncio.to_thread(_enrich_candidates, picked[: max(top_k, len(exact))])
    for r in recs:
        r.pop("score", None)
        r.pop("snippet", None) if r.get("evidence") else None
    return {"query": text, "query_en": english, "recommendations": recs, "not_found": not_found,
            "provider": provider, "model": model, "warning": warning}
