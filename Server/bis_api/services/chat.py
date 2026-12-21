"""Chat retrieval and context formatting."""

if "." in __package__:
    from ..runtime import log, settings
    from ..services.catalogue import _qdrant_sid
    from ..services.retrieval import _hybrid_search, _qdrant_hits_to_dict
else:
    from runtime import log, settings
    from services.catalogue import _qdrant_sid
    from services.retrieval import _hybrid_search, _qdrant_hits_to_dict


def _retrieve_chat_context(query: str, focus: list[str]) -> list[dict]:
    hits: list[dict] = []
    indexed_focus = [q for q in (_qdrant_sid(s) for s in focus) if q]
    if indexed_focus:
        for qid in indexed_focus[:4]:
            try:
                hits.extend(_qdrant_hits_to_dict(_hybrid_search(query, 5, standard_id=qid).points))
            except Exception as exc:
                log.warning("chat retrieval failed for %s: %s", qid, exc)
    if len(hits) < settings.CHAT_CONTEXT_CHUNKS:
        try:
            hits.extend(_qdrant_hits_to_dict(_hybrid_search(query, settings.CHAT_CONTEXT_CHUNKS).points))
        except Exception as exc:
            log.warning("chat retrieval failed: %s", exc)
    seen, out = set(), []
    for hit in hits:
        key = (hit.get("standard_id"), hit.get("chunk_id"))
        if key in seen:
            continue
        seen.add(key)
        out.append(hit)
    return out[: settings.CHAT_CONTEXT_CHUNKS]


def _format_context(hits: list[dict]) -> str:
    if not hits:
        return "No indexed section was retrieved."
    blocks = []
    for i, hit in enumerate(hits, start=1):
        path = " > ".join(hit.get("hierarchy_path") or [])
        blocks.append(f"[{i}] {hit.get('standard_id')} | {path} | pages {hit.get('page_numbers')}\n{hit.get('snippet')}")
    return "\n\n".join(blocks)
