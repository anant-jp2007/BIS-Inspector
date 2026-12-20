"""Standards metadata and normative relationships."""

from typing import Any
from typing import Optional

if "." in __package__:
    from ..domain.standards import _compact_is, normalize_is
    from ..runtime import _memgraph, log
    from ..services.catalogue import _std_info
else:
    from domain.standards import _compact_is, normalize_is
    from runtime import _memgraph, log
    from services.catalogue import _std_info


def _find_in_mapping(data: dict, is_number: str) -> Optional[Any]:
    target = normalize_is(is_number)
    compact = _compact_is(is_number)

    if target in data:
        return data[target]
    if is_number in data:
        return data[is_number]

    for key, value in data.items():
        if isinstance(key, str) and (_compact_is(key) == compact or normalize_is(key) == target):
            return value

    # Also support {"standards": [{"is_number": ..., ...}]} and similar lists.
    for list_key in ("standards", "items", "records", "data", "certifications", "revisions"):
        items = data.get(list_key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            candidate = item.get("is_number") or item.get("is") or item.get("standard") or item.get("standard_id")
            if candidate and _compact_is(str(candidate)) == compact:
                return item
    return None


def _standard_metadata(is_numbers: list[str]) -> dict[str, dict]:
    """Catalogue metadata for a list of standards (committee, department, classification)."""
    ids = [x for x in dict.fromkeys(is_numbers) if x]
    if not ids:
        return {}
    out: dict[str, dict] = {sid: _std_info(sid) for sid in ids}
    try:
        with _memgraph.session() as s:
            rows = s.run(
                """
                MATCH (st:Standard)
                WHERE st.is_number IN $ids
                OPTIONAL MATCH (c:Committee)-[:HAS_STANDARD]->(st)
                OPTIONAL MATCH (d:Department)-[:HAS_COMMITTEE]->(c)
                OPTIONAL MATCH (st)-[:IN_GROUP]->(g:Group)
                OPTIONAL MATCH (st)-[:IN_SUBGROUP]->(sg:SubGroup)
                OPTIONAL MATCH (st)-[:IN_SUBSUBGROUP]->(ssg:SubSubGroup)
                RETURN st.is_number AS is_number,
                       st.source_pdf AS source_pdf,
                       c.code AS committee_code, c.title AS committee_title,
                       d.alias AS dept_alias, d.name AS dept_name,
                       g.name AS group_name, sg.name AS subgroup_name, ssg.name AS subsubgroup_name
                """,
                ids=ids,
            ).data()
            for row in rows:
                out.setdefault(row["is_number"], _std_info(row["is_number"])).update(
                    {k: v for k, v in row.items() if v is not None}
                )
    except Exception as exc:
        log.warning("bulk standard metadata failed: %s", exc)
    return out


def _related_bulk(ids: list[str], per: int = 6) -> dict[str, list[dict]]:
    """Allied standards (any Standard-Standard relationship in Memgraph) for many standards at once."""
    out: dict[str, list[dict]] = {sid: [] for sid in ids}
    if not ids:
        return out
    try:
        with _memgraph.session() as s:
            rows = s.run(
                """
                MATCH (st:Standard)-[r]->(x:Standard)
                WHERE st.is_number IN $ids AND x.is_number <> st.is_number
                RETURN st.is_number AS src, x.is_number AS id, type(r) AS rel, true AS outgoing
                """, ids=ids).data()
            rows += s.run(
                """
                MATCH (x:Standard)-[r]->(st:Standard)
                WHERE st.is_number IN $ids AND x.is_number <> st.is_number
                RETURN st.is_number AS src, x.is_number AS id, type(r) AS rel, false AS outgoing
                """, ids=ids).data()
    except Exception as exc:
        log.warning("related lookup failed: %s", exc)
        return out
    seen: set[tuple] = set()
    rows.sort(key=lambda r: 0 if r["outgoing"] else 1)
    for r in rows:
        key = (r["src"], r["id"])
        if key in seen or len(out[r["src"]]) >= per:
            continue
        seen.add(key)
        info = _std_info(r["id"])
        out[r["src"]].append({
            "is_number": r["id"], "title": info.get("title", ""), "type": info["type"],
            "type_label": info["type_label"], "relation": _relation_label(r["rel"], r["outgoing"]),
            "indexed": info["indexed"],
        })
    return out


def _relation_label(rel: str, outgoing: bool) -> str:
    rel = (rel or "").upper()
    if rel == "REFERS_TO":
        return "Normative reference" if outgoing else "Referenced by"
    return rel.replace("_", " ").title() + ("" if outgoing else " (incoming)")
