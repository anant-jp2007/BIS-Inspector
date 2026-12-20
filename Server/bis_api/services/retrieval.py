"""Search candidate enrichment and Qdrant hybrid retrieval."""

from qdrant_client.models import Fusion
from qdrant_client.models import FusionQuery
from qdrant_client.models import Prefetch
from qdrant_client.models import SparseVector
from typing import Optional

if "." in __package__:
    from ..domain.standards import classify_standard
    from ..retrieval.filters import _qdrant_filter
    from ..runtime import _qdrant, dense_model, settings, sparse_model
    from ..services.catalogue import _catalogue_id_for_qdrant, _editions, _is_indexed, _std_info
    from ..services.compliance import _compliance_summary
    from ..services.standards_data import _related_bulk, _standard_metadata
else:
    from domain.standards import classify_standard
    from retrieval.filters import _qdrant_filter
    from runtime import _qdrant, dense_model, settings, sparse_model
    from services.catalogue import _catalogue_id_for_qdrant, _editions, _is_indexed, _std_info
    from services.compliance import _compliance_summary
    from services.standards_data import _related_bulk, _standard_metadata


def _enrich_candidates(items: list[dict]) -> list[dict]:
    """Attach catalogue metadata, type tags, indexed status, related standards, compliance."""
    ids = [x["is_number"] for x in items]
    meta = _standard_metadata(ids)
    related = _related_bulk(ids)
    out = []
    for item in items:
        sid = item["is_number"]
        m = meta.get(sid) or _std_info(sid)
        title = item.get("title") or m.get("title") or ""
        cls = classify_standard(title) if title else {"type": m.get("type", "general"), "type_label": m.get("type_label", "General"), "tags": m.get("tags", [])}
        matches = item.get("matches") or []
        if not matches:
            if item.get("source") == "exact":
                matches.append("IS number named in query")
            if item.get("evidence"):
                matches.append(f"Section: {item['evidence'][0]['section'][:32]}")
            if item.get("source") == "catalogue":
                matches.append("Catalogue title match")
            matches.append(cls.get("type_label", "Standard"))
        out.append({
            **item,
            "matches": matches[:4],
            "title": title or sid,
            "year": m.get("year"),
            "dept": m.get("dept_alias") or m.get("dept"),
            "committee": m.get("committee_code") or m.get("committee"),
            "committee_title": m.get("committee_title"),
            **cls,
            "indexed": _is_indexed(sid),
            "content_status": "indexed" if _is_indexed(sid) else "catalogue_only",
            "related": related.get(sid, []),
            "compliance": _compliance_summary(sid),
            "latest_edition": (_editions(sid) or [sid])[0],
        })
    return out


def _hybrid_search(text: str, limit: int, standard_id: Optional[str] = None, dept: Optional[str] = None, kind: Optional[str] = None):
    dq = dense_model().encode(text, normalize_embeddings=True).tolist()
    sq = list(sparse_model().embed([text]))[0]
    flt = _qdrant_filter(standard_id=standard_id, dept=dept, kind=kind)
    return _qdrant.query_points(
        collection_name=settings.QDRANT_COLLECTION,
        prefetch=[
            Prefetch(query=dq, using="dense", filter=flt, limit=max(limit, 10)),
            Prefetch(
                query=SparseVector(indices=sq.indices.tolist(), values=sq.values.tolist()),
                using="sparse",
                filter=flt,
                limit=max(limit, 10),
            ),
        ],
        query=FusionQuery(fusion=Fusion.RRF),
        limit=limit,
    )


def _qdrant_hits_to_dict(points) -> list[dict]:
    hits = []
    for h in points:
        p = h.payload or {}
        hits.append(
            {
                "score": round(float(h.score or 0), 4),
                "standard_id": _catalogue_id_for_qdrant(p.get("standard_id") or "") if p.get("standard_id") else None,
                "qdrant_id": p.get("standard_id"),
                "kind": p.get("kind") or "section",
                "chunk_id": p.get("chunk_id") or p.get("table_id"),
                "heading_number": p.get("heading_number") or "",
                "heading_title": p.get("heading_title") or p.get("heading") or "",
                "hierarchy_path": p.get("hierarchy_path") or [],
                "page_numbers": p.get("page_numbers") or p.get("page") or [],
                "snippet": (p.get("text") or p.get("markdown") or "")[:700],
                "dept": p.get("dept"),
            }
        )
    return hits
