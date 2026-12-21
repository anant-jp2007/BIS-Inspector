"""Diagnostic endpoints used by the existing API."""

from fastapi import APIRouter
from typing import Any
import asyncio

if "." in __package__:
    from ..llm.providers import _chat_endpoint
    from ..runtime import _memgraph
    from ..services.catalogue import _INDEXED
    from ..services.llm import _call_llm, _llm_available, _llm_candidates, _llm_text
else:
    from llm.providers import _chat_endpoint
    from runtime import _memgraph
    from services.catalogue import _INDEXED
    from services.llm import _call_llm, _llm_available, _llm_candidates, _llm_text


router = APIRouter()


@router.get("/llm-test")
async def llm_test():
    if not _llm_available():
        return {"ok": False, "error": "No LLM API key configured."}
    try:
        response, provider, model = await asyncio.to_thread(
            _call_llm, [{"role": "system", "content": "You are a test."},
                        {"role": "user", "content": "Reply with the single word: hello"}], 50, 30)
        endpoint = next((_chat_endpoint(b) for p, _, b, m in _llm_candidates() if p == provider), None)
        return {"ok": True, "provider": provider, "model": model, "endpoint": endpoint,
                "status": response.status_code, "text": _llm_text(response)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@router.get("/debug/sections")
def debug_sections(q: str = "456"):
    with _memgraph.session() as s:
        a = s.run("MATCH (sec:Section) WHERE sec.standard_id CONTAINS $q RETURN DISTINCT sec.standard_id AS sid, count(*) AS n", q=q).data()
        b = s.run("MATCH (st:Standard)-[:HAS_SECTION]->(sec) WHERE st.is_number CONTAINS $q RETURN DISTINCT st.is_number AS sid, count(*) AS n", q=q).data()
        c = s.run("MATCH (st:Standard) WHERE st.is_number CONTAINS $q RETURN st.is_number AS sid LIMIT 20", q=q).data()
    return {"by_prop": a, "by_rel": b, "nodes": c}


@router.get("/debug/schema")
def debug_schema():
    """Quick look at what is in Memgraph (labels, relationship types, sample properties)."""
    out: dict[str, Any] = {}
    with _memgraph.session() as s:
        out["labels"] = s.run("MATCH (n) UNWIND labels(n) AS l RETURN l AS label, count(*) AS n ORDER BY n DESC").data()
        out["relationships"] = s.run("MATCH ()-[r]->() RETURN type(r) AS type, count(*) AS n ORDER BY n DESC").data()
        out["standard_sample"] = s.run("MATCH (st:Standard) RETURN properties(st) AS p LIMIT 3").data()
        out["std_std_rels"] = s.run("MATCH (:Standard)-[r]->(:Standard) RETURN type(r) AS type, count(*) AS n").data()
    out["indexed_sample"] = list(_INDEXED.values())[:10]
    return out
