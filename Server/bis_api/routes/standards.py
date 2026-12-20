"""Standards, comparisons, departments, committees, and graph endpoints."""

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
from typing import Optional
import asyncio
import json
import re

if "." in __package__:
    from ..domain.standards import normalize_is
    from ..retrieval.filters import _qdrant_filter
    from ..runtime import _memgraph, _qdrant, log, settings
    from ..services.accounts import current_user_optional, log_activity
    from ..services.catalogue import _editions, _is_indexed, _qdrant_sid, _standard_lookup, _std_info
    from ..services.compliance import _compliance_record, _compliance_summary
    from ..services.llm import _call_llm, _llm_available, _llm_text
    from ..services.retrieval import _hybrid_search, _qdrant_hits_to_dict
    from ..services.revisions import get_revision
    from ..services.search import _evidence
    from ..services.standards_data import _related_bulk, _relation_label, _standard_metadata
    from ..services.utils import _extract_json
else:
    from domain.standards import normalize_is
    from retrieval.filters import _qdrant_filter
    from runtime import _memgraph, _qdrant, log, settings
    from services.accounts import current_user_optional, log_activity
    from services.catalogue import _editions, _is_indexed, _qdrant_sid, _standard_lookup, _std_info
    from services.compliance import _compliance_record, _compliance_summary
    from services.llm import _call_llm, _llm_available, _llm_text
    from services.retrieval import _hybrid_search, _qdrant_hits_to_dict
    from services.revisions import get_revision
    from services.search import _evidence
    from services.standards_data import _related_bulk, _relation_label, _standard_metadata
    from services.utils import _extract_json


router = APIRouter()


def _resolve_or_404(is_number: str) -> str:
    sid = _standard_lookup(is_number)
    if not sid:
        raise HTTPException(404, f"{normalize_is(is_number)} is not in the BIS catalogue loaded in this system.")
    return sid


COMPARE_ASPECTS = [
    ("scope", "Scope", "scope this standard prescribes covers"),
    ("product", "Product form", "requirements description material grade form size shape characteristics"),
    ("testing", "Testing", "methods of test determination test procedure requirements table limits"),
    ("application", "Application", "intended use application suitable for purpose"),
    ("sampling", "Sampling & marking", "sampling representative samples packing marking labelling"),
]

COMPARE_PROMPT = """You compare Indian Standards for a procurement officer.
For each standard and each aspect, write one short plain-English line (max 22 words) using ONLY the excerpt given.
If the excerpt is missing or irrelevant, write "Not stated in indexed text".
Return JSON only: {{"<IS number>": {{"scope":"...","product":"...","testing":"...","application":"...","sampling":"..."}}}}
"""


def _compare_one(sid: str) -> dict:
    info = _std_info(sid)
    qid = _qdrant_sid(sid)
    aspects = {}
    for key, label, query in COMPARE_ASPECTS:
        ev = None
        if qid:
            try:
                hits = _qdrant_hits_to_dict(_hybrid_search(query, 3, standard_id=qid).points)
                hits = [h for h in hits if h.get("snippet")]
                if key != "scope":  # prefer a clause other than Scope for the other aspects
                    hits.sort(key=lambda h: 1 if "SCOPE" in (h.get("heading_title") or "").upper() else 0)
                if hits:
                    ev = _evidence(hits[0])
            except Exception as exc:
                log.warning("compare retrieval failed for %s: %s", sid, exc)
        aspects[key] = {"label": label, "evidence": ev, "summary": None}
    refs = [r for r in _related_bulk([sid], per=40)[sid] if r["relation"] == "Normative reference"]
    return {"is_number": sid, "title": info.get("title", ""), "type": info["type"], "type_label": info["type_label"],
            "indexed": info["indexed"], "year": info.get("year"), "aspects": aspects,
            "references": refs[:12], "compliance": _compliance_summary(sid)}


@router.get("/compare")
async def compare(a: str, b: str, user: Optional[dict] = Depends(current_user_optional)):
    """Side-by-side comparison of two standards across scope, product form, testing, application, references."""
    sids = [_resolve_or_404(a), _resolve_or_404(b)]
    items = await asyncio.gather(*[asyncio.to_thread(_compare_one, sid) for sid in sids])
    if _llm_available() and any(i["indexed"] for i in items):
        payload = {i["is_number"]: {k: (v["evidence"] or {}).get("snippet", "")[:500] for k, v in i["aspects"].items()} for i in items}
        try:
            response, _, _ = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": COMPARE_PROMPT},
                            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}], 1400, 60, True)
            parsed = _extract_json(_llm_text(response))
            for i in items:
                summ = parsed.get(i["is_number"]) or {}
                for k, v in i["aspects"].items():
                    if summ.get(k) and v["evidence"]:
                        v["summary"] = str(summ[k])[:220]
        except Exception as exc:
            log.warning("compare summarisation failed: %s", exc)
    ra = {r["is_number"] for r in items[0]["references"]}
    rb = {r["is_number"] for r in items[1]["references"]}
    log_activity(user, "compare", f"Compared {sids[0]} with {sids[1]}", sids[0])
    return {"standards": items, "shared_references": sorted(ra & rb)}


@router.get("/standards/{is_number:path}/candidates")
def compare_candidates(is_number: str):
    """Good comparison partners: other editions, same committee, and closely related standards."""
    sid = _resolve_or_404(is_number)
    info = _std_info(sid)
    out: list[str] = [e for e in _editions(sid) if e != sid]
    try:
        with _memgraph.session() as s:
            rows = s.run(
                """
                MATCH (c:Committee)-[:HAS_STANDARD]->(st:Standard {is_number:$sid})
                MATCH (c)-[:HAS_STANDARD]->(x:Standard) WHERE x.is_number <> $sid
                RETURN x.is_number AS id LIMIT 300
                """, sid=sid).data()
        same = [_standard_lookup(r["id"]) or r["id"] for r in rows]
        same.sort(key=lambda x: (0 if _std_info(x)["type"] == info["type"] else 1, 0 if _is_indexed(x) else 1))
        out += same
    except Exception as exc:
        log.warning("candidate lookup failed: %s", exc)
    out += [r["is_number"] for r in _related_bulk([sid], per=10)[sid]]
    seen, res = set(), []
    for x in out:
        if x not in seen and x != sid:
            seen.add(x)
            i = _std_info(x)
            res.append({"is_number": x, "title": i.get("title", ""), "type": i["type"], "type_label": i["type_label"], "indexed": i["indexed"]})
    return res[:20]


@router.get("/standards/{is_number:path}/referrals")
def get_referrals(is_number: str):
    sid = _resolve_or_404(is_number)
    rel = _related_bulk([sid], per=100)[sid]
    return {"referred_to": [r for r in rel if r["relation"] == "Normative reference"],
            "referred_by": [r for r in rel if r["relation"] == "Referenced by"],
            "other": [r for r in rel if r["relation"] not in {"Normative reference", "Referenced by"}]}


@router.get("/standards/{is_number:path}/compliance")
def get_compliance(is_number: str):
    sid = _standard_lookup(is_number) or normalize_is(is_number)
    record = _compliance_record(sid)
    if record is None:
        return {"is_number": sid, "available": False,
                "status": "Not listed under any BIS compulsory certification scheme",
                "note": "Checked against Scheme-I (ISI), Scheme-II (CRS), Scheme-IV, Scheme-X and Hallmarking lists. "
                        "Voluntary BIS certification may still be available."}
    return {"is_number": sid, "available": True, "demo": False, "data": record}


router.add_api_route("/standards/{is_number:path}/revision", get_revision, methods=["GET"])


def _std_node(sid: str, focus: bool = False, relation: str = "") -> dict:
    info = _std_info(sid)
    return {"id": sid, "label": sid, "title": info.get("title", ""), "kind": "standard",
            "std_type": info["type"], "std_type_label": info["type_label"], "indexed": info["indexed"],
            "focus": focus, "relation": relation, "dept": info.get("dept"), "committee": info.get("committee")}


@router.get("/graph/standard/{is_number:path}/neighbors")
def graph_standard_neighbors(is_number: str, limit: int = 40, hierarchy: bool = True):
    """Focused neighbourhood: allied standards (any Standard-Standard edge), the
    Department -> Committee chain, and the separate Group -> SubGroup -> SubSubGroup classification."""
    sid = _resolve_or_404(is_number)
    nodes: dict[str, dict] = {sid: _std_node(sid, focus=True)}
    edges: list[dict] = []
    with _memgraph.session() as s:
        rows = s.run(
            """
            MATCH (st:Standard {is_number:$sid})-[r]->(x:Standard)
            WHERE x.is_number <> st.is_number
            RETURN x.is_number AS id, type(r) AS rel, true AS outgoing
            LIMIT $lim
            """, sid=sid, lim=limit).data()
        rows += s.run(
            """
            MATCH (x:Standard)-[r]->(st:Standard {is_number:$sid})
            WHERE x.is_number <> st.is_number
            RETURN x.is_number AS id, type(r) AS rel, false AS outgoing
            LIMIT $lim
            """, sid=sid, lim=limit).data()
        for r in rows:
            label = _relation_label(r["rel"], r["outgoing"])
            nodes.setdefault(r["id"], _std_node(r["id"], relation=label))
            src, dst = (sid, r["id"]) if r["outgoing"] else (r["id"], sid)
            edges.append({"source": src, "target": dst, "type": r["rel"], "label": label})
        if hierarchy:
            m = s.run(
                """
                MATCH (st:Standard {is_number:$sid})
                OPTIONAL MATCH (c:Committee)-[:HAS_STANDARD]->(st)
                OPTIONAL MATCH (d:Department)-[:HAS_COMMITTEE]->(c)
                OPTIONAL MATCH (st)-[:IN_GROUP]->(g:Group)
                OPTIONAL MATCH (st)-[:IN_SUBGROUP]->(sg:SubGroup)
                OPTIONAL MATCH (st)-[:IN_SUBSUBGROUP]->(ssg:SubSubGroup)
                OPTIONAL MATCH (c)-[:HAS_STANDARD]->(sib:Standard)
                RETURN c.code AS committee, c.title AS committee_title, d.alias AS dept, d.name AS dept_name,
                       g.name AS g, sg.name AS sg, ssg.name AS ssg, count(DISTINCT sib) AS committee_size
                LIMIT 1
                """, sid=sid).single()
            if m:
                if m["committee"]:
                    cid = f"committee:{m['committee']}"
                    nodes[cid] = {"id": cid, "label": m["committee"], "title": m["committee_title"] or "",
                                  "kind": "committee", "count": m["committee_size"]}
                    edges.append({"source": cid, "target": sid, "type": "HAS_STANDARD", "label": "Committee"})
                    if m["dept"]:
                        did = f"department:{m['dept']}"
                        nodes[did] = {"id": did, "label": m["dept"], "title": m["dept_name"] or "", "kind": "department"}
                        edges.append({"source": did, "target": cid, "type": "HAS_COMMITTEE", "label": "Department"})
                chain = [("group", m["g"]), ("subgroup", m["sg"]), ("subsubgroup", m["ssg"])]
                prev = None
                for kind, name in chain:
                    if not name:
                        continue
                    nid = f"{kind}:{name}"
                    nodes[nid] = {"id": nid, "label": name, "title": name, "kind": kind}
                    if prev:
                        edges.append({"source": prev, "target": nid, "type": "HAS_" + kind.upper(), "label": "Classification"})
                    prev = nid
                if prev:
                    edges.append({"source": prev, "target": sid, "type": "CLASSIFIES", "label": "Classification"})
    return {"focus": sid, "nodes": list(nodes.values()), "edges": edges}


def _sections_from_qdrant(sid: str) -> tuple[list[dict], int]:
    """Section outline rebuilt from Qdrant chunk payloads (used when Memgraph has no section tree yet)."""
    qid = _qdrant_sid(sid)
    if not qid:
        return [], 0
    points, offset, n_tables = [], None, 0
    try:
        while len(points) < 800:
            batch, offset = _qdrant.scroll(settings.QDRANT_COLLECTION, scroll_filter=_qdrant_filter(standard_id=qid),
                                           limit=256, offset=offset, with_payload=True, with_vectors=False)
            points.extend(batch)
            if offset is None:
                break
    except Exception as exc:
        log.warning("qdrant section scroll failed for %s: %s", sid, exc)
        return [], 0
    out = []
    for pt in points:
        p = pt.payload or {}
        if (p.get("kind") or "section") == "table":
            n_tables += 1
            continue
        hn, ht = p.get("heading_number") or "", p.get("heading_title") or p.get("heading") or ""
        if not (hn or ht):
            continue
        path = p.get("hierarchy_path") or []
        pages = p.get("page_numbers") or p.get("page") or []
        out.append({"uid": p.get("uid") or str(pt.id), "chunk_id": p.get("chunk_id"),
                    "level": p.get("level") or max(1, len(path)), "hn": hn, "ht": ht, "path": path,
                    "text": (p.get("text") or "")[:1500], "pages": pages if isinstance(pages, list) else [pages]})
    out.sort(key=lambda x: str(x.get("chunk_id") or ""))
    return out, n_tables


@router.get("/standards/{is_number:path}")
def get_standard(is_number: str, user: Optional[dict] = Depends(current_user_optional)):
    sid = _resolve_or_404(is_number)
    meta = _standard_metadata([sid])[sid]
    indexed = _is_indexed(sid)
    sections, tables = [], []
    if indexed:
        try:
            with _memgraph.session() as s:
                sections = s.run(
                    """
                    MATCH (st:Standard {is_number:$sid})-[:HAS_SECTION|HAS_CHILD*1..8]->(sec:Section)
                    RETURN DISTINCT sec.uid AS uid, sec.chunk_id AS chunk_id,
                           sec.level AS level, sec.heading_number AS hn,
                           sec.heading_title AS ht, sec.hierarchy_path AS path,
                           left(coalesce(sec.text, ''), 1500) AS text, sec.page_numbers AS pages
                    ORDER BY sec.chunk_id
                    LIMIT 400
                    """, sid=sid).data()
                tables = s.run(
                    """
                    MATCH (st:Standard {is_number:$sid})-[:HAS_SECTION|HAS_CHILD*0..8]->
                          (sec:Section)-[:REFERENCES_TABLE]->(t:Table)
                    RETURN DISTINCT t.table_id AS table_id, t.page AS page, t.n_rows AS rows
                    LIMIT 100
                    """, sid=sid).data()
        except Exception as exc:
            log.warning("section load failed for %s: %s", sid, exc)
        if not sections:
            sections, n_tables = _sections_from_qdrant(sid)
            if n_tables and not tables:
                tables = [{"table_id": f"t{i + 1}", "page": None, "rows": None} for i in range(n_tables)]
    related = _related_bulk([sid], per=60)[sid]
    log_activity(user, "view_standard", f"Viewed {sid}", sid, {"title": meta.get("title", "")})
    return {
        "standard": meta | {"is_number": sid, "indexed": indexed,
                            "content_status": "indexed" if indexed else "catalogue_only",
                            "requested": normalize_is(is_number)},
        "sections": sections,
        "tables": tables,
        "related": related,
        "compliance": get_compliance(sid),
        "revision": get_revision(sid),
    }


@router.get("/departments")
def departments():
    with _memgraph.session() as s:
        rows = s.run(
            """
            MATCH (d:Department)
            OPTIONAL MATCH (d)-[:HAS_COMMITTEE]->(c:Committee)
            OPTIONAL MATCH (c)-[:HAS_STANDARD]->(st:Standard)
            WITH d, count(DISTINCT c) AS committees, count(DISTINCT st) AS standards
            RETURN d.alias AS alias, d.name AS name, committees, standards
            ORDER BY alias
            """
        ).data()
    return rows


@router.get("/departments/{alias}/committees")
def department_committees(alias: str):
    """Committees under a department, with standard counts and how many are full-text indexed."""
    with _memgraph.session() as s:
        d = s.run("MATCH (d:Department {alias:$a}) RETURN d.alias AS alias, d.name AS name LIMIT 1", a=alias).single()
        if not d:
            raise HTTPException(404, f"Department '{alias}' not found")
        rows = s.run(
            """
            MATCH (d:Department {alias:$a})-[:HAS_COMMITTEE]->(c:Committee)
            OPTIONAL MATCH (c)-[:HAS_STANDARD]->(st:Standard)
            RETURN c.code AS code, c.title AS title, collect(st.is_number) AS ids
            ORDER BY code
            """, a=alias).data()
    out = []
    for r in rows:
        ids = [x for x in r["ids"] if x]
        title = re.sub(rf"^{re.escape(r['code'] or '')}\s*-\s*", "", r["title"] or "").strip()
        out.append({"code": r["code"], "title": title, "standards": len(ids),
                    "indexed": sum(1 for x in ids if _is_indexed(x))})
    return {"department": dict(d), "committees": out}


@router.get("/committees/{code}/standards")
def committee_standards(code: str):
    with _memgraph.session() as s:
        c = s.run("MATCH (c:Committee {code:$code}) RETURN c.code AS code, c.title AS title LIMIT 1", code=code).single()
        rows = s.run(
            """
            MATCH (c:Committee {code:$code})-[:HAS_STANDARD]->(st:Standard)
            RETURN st.is_number AS is_number
            ORDER BY st.is_number
            """,
            code=code,
        ).data()
    seen, out = set(), []
    for r in rows:
        sid = _standard_lookup(r["is_number"]) or r["is_number"]
        if sid in seen:
            continue
        seen.add(sid)
        info = _std_info(sid)
        out.append({"is_number": sid, "title": info.get("title", ""), "type": info["type"],
                    "type_label": info["type_label"], "indexed": info["indexed"], "year": info.get("year")})
    return {"committee": dict(c) if c else {"code": code}, "standards": out}


@router.get("/graph/committee/{code}")
def graph_committee(code: str, limit: int = 100):
    with _memgraph.session() as s:
        nodes = {}
        edges = []
        c = s.run(
            "MATCH (c:Committee {code:$code}) RETURN c.code AS id, c.title AS title LIMIT 1",
            code=code,
        ).single()
        if not c:
            raise HTTPException(404, f"Committee '{code}' not found")
        nodes[code] = {"id": code, "label": code, "title": c["title"], "group": "committee"}
        for row in s.run(
            """
            MATCH (c:Committee {code:$code})-[:HAS_STANDARD]->(st:Standard)
            RETURN st.is_number AS id, coalesce(st.title,st.pdf_title,'') AS title
            LIMIT $lim
            """,
            code=code,
            lim=limit,
        ).data():
            nodes[row["id"]] = {"id": row["id"], "label": row["id"], "title": row["title"], "group": "standard"}
            edges.append({"source": code, "target": row["id"], "type": "HAS_STANDARD"})
    return {"nodes": list(nodes.values()), "edges": edges}


@router.get("/graph/department/{alias}")
def graph_department(alias: str, limit: int = 200):
    with _memgraph.session() as s:
        nodes = {}
        edges = []
        d = s.run(
            "MATCH (d:Department {alias:$a}) RETURN d.alias AS id, d.name AS title LIMIT 1",
            a=alias,
        ).single()
        if not d:
            raise HTTPException(404, f"Department '{alias}' not found")
        nodes[alias] = {"id": alias, "label": alias, "title": d["title"], "group": "department"}
        for row in s.run(
            """
            MATCH (d:Department {alias:$a})-[:HAS_COMMITTEE]->(c:Committee)
            OPTIONAL MATCH (c)-[:HAS_STANDARD]->(st:Standard)
            RETURN c.code AS cid, c.title AS ctitle,
                   collect(DISTINCT st.is_number) AS standards
            LIMIT $lim
            """,
            a=alias,
            lim=limit,
        ).data():
            nodes[row["cid"]] = {"id": row["cid"], "label": row["cid"], "title": row["ctitle"], "group": "committee"}
            edges.append({"source": alias, "target": row["cid"], "type": "HAS_COMMITTEE"})
            for sid in (row["standards"] or [])[:20]:
                if sid:
                    nodes.setdefault(sid, {"id": sid, "label": sid, "title": "", "group": "standard"})
                    edges.append({"source": row["cid"], "target": sid, "type": "HAS_STANDARD"})
    return {"nodes": list(nodes.values()), "edges": edges}


@router.get("/graph/classification")
def graph_classification(limit: int = 800):
    # Intentionally independent of department/committee relationships.
    with _memgraph.session() as s:
        nodes = {}
        edges = []
        for row in s.run("MATCH (g:Group) RETURN g.name AS id LIMIT $lim", lim=limit).data():
            nodes[row["id"]] = {"id": row["id"], "label": row["id"], "title": row["id"], "group": "group"}
        for row in s.run(
            "MATCH (g:Group)-[:HAS_SUBGROUP]->(sg:SubGroup) RETURN g.name AS g, sg.name AS sg LIMIT $lim",
            lim=limit,
        ).data():
            nodes.setdefault(row["sg"], {"id": row["sg"], "label": row["sg"], "title": row["sg"], "group": "subgroup"})
            edges.append({"source": row["g"], "target": row["sg"], "type": "HAS_SUBGROUP"})
        for row in s.run(
            "MATCH (sg:SubGroup)-[:HAS_SUBSUBGROUP]->(ssg:SubSubGroup) RETURN sg.name AS sg, ssg.name AS ssg LIMIT $lim",
            lim=limit,
        ).data():
            nodes.setdefault(row["ssg"], {"id": row["ssg"], "label": row["ssg"], "title": row["ssg"], "group": "subsubgroup"})
            edges.append({"source": row["sg"], "target": row["ssg"], "type": "HAS_SUBSUBGROUP"})
        # Add only classification → standard edges, never classification → ministry.
        for row in s.run(
            """
            MATCH (st:Standard)-[:IN_SUBSUBGROUP]->(ssg:SubSubGroup)
            RETURN ssg.name AS src, st.is_number AS dst, coalesce(st.title,st.pdf_title,'') AS title
            LIMIT $lim
            """,
            lim=limit,
        ).data():
            nodes.setdefault(row["dst"], {"id": row["dst"], "label": row["dst"], "title": row["title"], "group": "standard"})
            edges.append({"source": row["src"], "target": row["dst"], "type": "CLASSIFIES"})
    return {"nodes": list(nodes.values()), "edges": edges}
