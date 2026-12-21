"""Build Qdrant metadata constraints for both retrieval paths."""

from typing import Optional

from qdrant_client.models import FieldCondition, Filter, MatchValue


def _qdrant_filter(standard_id: Optional[str] = None, dept: Optional[str] = None, kind: Optional[str] = None) -> Optional[Filter]:
    must = []
    if standard_id:
        must.append(FieldCondition(key="standard_id", match=MatchValue(value=standard_id)))
    if dept:
        must.append(FieldCondition(key="dept", match=MatchValue(value=dept)))
    if kind:
        must.append(FieldCondition(key="kind", match=MatchValue(value=kind)))
    return Filter(must=must) if must else None
