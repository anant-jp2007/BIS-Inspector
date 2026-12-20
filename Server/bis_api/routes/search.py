"""Search and recommendation API, with query preparation and ranking."""

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from typing import Optional
import asyncio

if "." in __package__:
    from ..domain.standards import IS_REGEX, normalize_is
    from ..schemas.requests import RecommendReq, SearchReq
    from ..services.accounts import current_user_optional, log_activity
    from ..services.catalogue import _catalogue_search, _qdrant_sid, _standard_lookup, _std_info
    from ..services.retrieval import _enrich_candidates, _hybrid_search, _qdrant_hits_to_dict
    from ..services.search import _detect_is, _evidence, _log_search, _recommend_core
else:
    from domain.standards import IS_REGEX, normalize_is
    from schemas.requests import RecommendReq, SearchReq
    from services.accounts import current_user_optional, log_activity
    from services.catalogue import _catalogue_search, _qdrant_sid, _standard_lookup, _std_info
    from services.retrieval import _enrich_candidates, _hybrid_search, _qdrant_hits_to_dict
    from services.search import _detect_is, _evidence, _log_search, _recommend_core


router = APIRouter()


@router.post("/search")
async def search(req: SearchReq, user: Optional[dict] = Depends(current_user_optional)):
    query = req.query.strip()
    if not query:
        raise HTTPException(400, "Enter a search query.")
    exact, not_found = _detect_is(query)
    target = _standard_lookup(req.standard_id) if req.standard_id else (exact[0] if exact else None)
    qid = _qdrant_sid(target) if target else None

    hits: list[dict] = []
    warning = None
    content_query = IS_REGEX.sub(" ", query).strip(" ,;:-")
    if qid and len(content_query) < 3:  # bare IS number: show the scope / overview sections
        content_query = f"scope {(_std_info(target).get('title') or '')}"
    if not (target and not qid):
        try:
            res = await asyncio.to_thread(_hybrid_search, content_query or query, req.limit * 3 if not qid else req.limit, qid, req.dept, req.kind)
            hits = _qdrant_hits_to_dict(res.points)
        except Exception as exc:
            warning = f"Search backend unavailable: {exc}"

    grouped: dict[str, dict] = {}
    for sid in exact:
        grouped[sid] = {"is_number": sid, "score": 1.0, "source": "exact", "evidence": []}
    for h in hits:
        sid = h["standard_id"]
        g = grouped.setdefault(sid, {"is_number": sid, "score": h["score"], "source": "content", "evidence": []})
        if len(g["evidence"]) < 3:
            g["evidence"].append(_evidence(h))
    if not exact:
        for c in _catalogue_search(query, 8):
            if c["standard_id"] not in grouped:
                grouped[c["standard_id"]] = {"is_number": c["standard_id"], "score": c["score"] * 0.01,
                                             "source": "catalogue", "evidence": []}
    standards = list(grouped.values())[: max(req.limit, len(exact))]
    for s_ in standards:
        if s_["evidence"]:
            s_["matched_section"] = s_["evidence"][0]["section"]
    enriched = await asyncio.to_thread(_enrich_candidates, standards)
    _log_search(user, query, "search", [x["is_number"] for x in enriched])
    return {
        "query": query,
        "normalized": [normalize_is(m.group(0)) for m in IS_REGEX.finditer(query)],
        "exact": exact,
        "not_found": not_found,
        "standards": enriched,
        "hits": hits[: req.limit],
        "warning": warning,
    }


@router.post("/recommend")
async def recommend(req: RecommendReq, user: Optional[dict] = Depends(current_user_optional)):
    out = await _recommend_core(req.description, req.language, req.top_k)
    _log_search(user, req.description, "recommend", [x["is_number"] for x in out["recommendations"]])
    log_activity(user, "recommend", f"Recommendations for: {req.description[:80]}")
    return out
