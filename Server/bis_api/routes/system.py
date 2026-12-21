"""Service readiness, metadata, and exact standard resolution."""

from typing import Any

from fastapi import APIRouter

if "." in __package__:
    from .. import runtime
    from ..services import catalogue
    from ..domain.standards import STANDARD_TYPE_LABELS, _compact_is, normalize_is
    from ..llm.providers import _chat_endpoint
    from ..runtime import _memgraph, _qdrant, settings
    from ..services.accounts import mdb
    from ..services.catalogue import (
        _CATALOGUE,
        _INDEXED,
        _catalogue_id_for_qdrant,
        _editions,
        _is_indexed,
        _load_catalogue,
        _load_indexed_ids,
        _standard_lookup,
    )
    from ..services.llm import _llm_candidates
    from ..tenders.pdf import _find_latex
else:
    import runtime
    import services.catalogue as catalogue
    from domain.standards import STANDARD_TYPE_LABELS, _compact_is, normalize_is
    from llm.providers import _chat_endpoint
    from runtime import _memgraph, _qdrant, settings
    from services.accounts import mdb
    from services.catalogue import (
        _CATALOGUE,
        _INDEXED,
        _catalogue_id_for_qdrant,
        _editions,
        _is_indexed,
        _load_catalogue,
        _load_indexed_ids,
        _standard_lookup,
    )
    from services.llm import _llm_candidates
    from tenders.pdf import _find_latex


router = APIRouter()


@router.get("/")
def root():
    return {"service": "bis-api", "version": "2.0.0", "docs": "/docs"}


@router.get("/health")
def health():
    out = {"status": "ok", "services": {}}
    try:
        cols = [x.name for x in _qdrant.get_collections().collections]
        out["services"]["qdrant"] = {"ok": True, "collections": cols, "indexed_standards": len(_INDEXED)}
    except Exception as exc:
        out["services"]["qdrant"] = {"ok": False, "error": str(exc)}
        out["status"] = "degraded"
    try:
        with _memgraph.session() as s:
            n = s.run("MATCH (n) RETURN count(n) AS n").single()["n"]
        out["services"]["memgraph"] = {"ok": True, "nodes": n, "catalogue_standards": len(_CATALOGUE["info"])}
    except Exception as exc:
        out["services"]["memgraph"] = {"ok": False, "error": str(exc)}
        out["status"] = "degraded"
    try:
        mdb().command("ping")
        out["services"]["mongo"] = {"ok": True}
    except Exception as exc:
        out["services"]["mongo"] = {"ok": False, "error": getattr(exc, "detail", str(exc))}
        out["status"] = "degraded"
    cands = _llm_candidates()
    out["services"]["llm"] = {
        "ok": bool(cands),
        "providers": [{"provider": p, "model": m, "endpoint": _chat_endpoint(b)} for p, _, b, m in cands],
    }
    out["services"]["models_ready"] = runtime._dense is not None and runtime._sparse is not None
    engine, kind = _find_latex()
    out["services"]["latex"] = {"ok": bool(engine) or settings.LATEX_REMOTE, "engine": engine or ("texlive.net" if settings.LATEX_REMOTE else None)}
    return out


@router.get("/metadata")
def metadata():
    result: dict[str, Any] = {"departments": 0, "committees": 0, "standards": 0, "qdrant_points": None}
    try:
        with _memgraph.session() as s:
            row = s.run(
                """
                MATCH (d:Department)
                WITH count(d) AS departments
                MATCH (c:Committee)
                WITH departments, count(c) AS committees
                MATCH (st:Standard)
                RETURN departments, committees, count(st) AS standards
                """
            ).single()
            if row:
                result.update(dict(row))
    except Exception as exc:
        result["error"] = str(exc)
    try:
        result["qdrant_points"] = _qdrant.count(settings.QDRANT_COLLECTION).count
    except Exception:
        pass
    if not catalogue._INDEXED_READY:
        _load_indexed_ids()
    indexed_ids = [_catalogue_id_for_qdrant(q) for q in _INDEXED.values()]
    by_dept: dict[str, int] = {}
    for sid in indexed_ids:
        d = (_load_catalogue()["info"].get(sid) or {}).get("dept") or "?"
        by_dept[d] = by_dept.get(d, 0) + 1
    result["indexed_standards"] = len(indexed_ids)
    result["indexed_by_dept"] = by_dept
    type_counts: dict[str, int] = {}
    for info in _load_catalogue()["info"].values():
        type_counts[info["type"]] = type_counts.get(info["type"], 0) + 1
    result["types"] = type_counts
    result["type_labels"] = STANDARD_TYPE_LABELS
    return result


@router.get("/resolve")
def resolve(q: str):
    """Normalize an IS number and resolve it against the catalogue."""
    norm = normalize_is(q)
    sid = _standard_lookup(q)
    return {
        "input": q, "normalized": norm, "is_number": sid,
        "found": bool(sid), "indexed": _is_indexed(sid) if sid else False,
        "exact_edition": bool(sid) and _compact_is(sid) == _compact_is(norm),
        "editions": _editions(sid) if sid else [],
    }
