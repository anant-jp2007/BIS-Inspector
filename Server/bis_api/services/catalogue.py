"""Standards catalogue and indexed IDs shared by search and API routes."""

from typing import Any
from typing import Optional
import re
import threading
import time

if "." in __package__:
    from ..domain.standards import _base_is, _compact_is, _year_of, classify_standard, normalize_is
    from ..runtime import _memgraph, _qdrant, log, settings
else:
    from domain.standards import _base_is, _compact_is, _year_of, classify_standard, normalize_is
    from runtime import _memgraph, _qdrant, log, settings


# --- Catalogue cache (Memgraph Standard nodes) ---------------------------------
_CATALOGUE: dict[str, Any] = {"ts": 0.0, "by_compact": {}, "by_base": {}, "info": {}}
_CATALOGUE_LOCK = threading.Lock()


def _clean_title(*values) -> str:
    """Catalogue titles are 'English\nHindi'; keep the English line (fall back to whatever exists)."""
    for v in values:
        if v and str(v).strip():
            text = str(v).replace("ï¿½", " — ").replace("\ufffd", " — ")
            lines = [x.strip() for x in text.splitlines() if x.strip()]
            latin = [x for x in lines if sum(ch.isascii() for ch in x) > 0.7 * len(x)]
            out = re.sub(r"\s+", " ", (latin or lines)[0]).strip()
            return re.sub(r"(\s*—\s*)+", " — ", out).strip(" —")
    return ""


def _load_catalogue(force: bool = False) -> dict:
    if _CATALOGUE["by_compact"] and not force and time.time() - _CATALOGUE["ts"] < 900:
        return _CATALOGUE
    with _CATALOGUE_LOCK:
        if _CATALOGUE["by_compact"] and not force and time.time() - _CATALOGUE["ts"] < 900:
            return _CATALOGUE
        try:
            with _memgraph.session() as s:
                rows = s.run(
                    """
                    MATCH (st:Standard)
                    OPTIONAL MATCH (c:Committee)-[:HAS_STANDARD]->(st)
                    OPTIONAL MATCH (d:Department)-[:HAS_COMMITTEE]->(c)
                    RETURN st.is_number AS id, st.title AS title, st.pdf_title AS pdf_title,
                           st.year AS year, st.status AS status, c.code AS committee, d.alias AS dept
                    """
                ).data()
        except Exception as exc:
            log.warning("catalogue load failed: %s", exc)
            return _CATALOGUE
        by_compact, by_base, info = {}, {}, {}
        # Prefer nodes whose id is already canonical when the catalogue holds duplicate spellings
        # (e.g. 'IS 18082:2022' and 'IS 18082 : 2022').
        rows.sort(key=lambda r: 0 if r.get("id") and normalize_is(r["id"]) == r["id"] else 1)
        for r in rows:
            sid = r.get("id")
            if not sid:
                continue
            title = _clean_title(r.get("title"), r.get("pdf_title"))
            c = _compact_is(sid)
            if c in by_compact:
                prev = info.get(by_compact[c])
                if prev is not None and not prev.get("title") and title:
                    prev["title"] = title
                    prev["_words"] = set(_words(title))
                    prev.update(classify_standard(title))
                continue
            by_compact[c] = sid
            by_base.setdefault(_compact_is(_base_is(sid)), []).append(sid)
            info[sid] = {
                "title": title,
                "year": r.get("year") or _year_of(sid),
                "status": r.get("status"),
                "committee": r.get("committee"),
                "dept": r.get("dept"),
                "_words": set(_words(title)),
            } | classify_standard(title)
        for ids in by_base.values():
            ids.sort(key=lambda x: _year_of(x) or 0, reverse=True)
        _CATALOGUE.update(ts=time.time(), by_compact=by_compact, by_base=by_base, info=info)
        log.info("catalogue loaded: %d standards", len(info))
    return _CATALOGUE


def _standard_lookup(is_number: str) -> Optional[str]:
    """Resolve any IS spelling to the Memgraph Standard id.

    Exact edition first; if the edition is not given (or not in the catalogue),
    fall back to the latest edition of the same IS number/part.
    """
    if not is_number:
        return None
    cat = _load_catalogue()
    hit = cat["by_compact"].get(_compact_is(is_number))
    if hit:
        return hit
    editions = cat["by_base"].get(_compact_is(_base_is(is_number)))
    return editions[0] if editions else None


def _editions(sid: str) -> list[str]:
    return list(_load_catalogue()["by_base"].get(_compact_is(_base_is(sid)), []))


def _std_info(sid: str) -> dict:
    info = _load_catalogue()["info"].get(sid) or {}
    base = {k: v for k, v in info.items() if not k.startswith("_")}
    if not base:
        base = {"title": "", "year": _year_of(sid)} | classify_standard("")
    return {"is_number": sid} | base | {"indexed": _is_indexed(sid)}


_STOP = set("""a an and are as at be by for from in into is it of on or the to with without
shall should will this that these those use used using per any all its their our your we i
need needs want find relevant standard standards indian bis is required requirement requirements
procurement procure buy purchase supply tender please give me show list which what about""".split())


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z0-9\-]{2,}", (text or "").lower()) if w not in _STOP]


def _catalogue_search(text: str, limit: int = 10) -> list[dict]:
    """Keyword match over catalogue titles. Covers the whole BIS catalogue,
    including departments whose PDFs are not yet in the RAG index."""
    q = set(_words(text))
    if not q:
        return []
    scored = []
    for sid, info in _load_catalogue()["info"].items():
        words = info.get("_words") or set()
        if not words:
            continue
        overlap = q & words
        # also allow prefix matches (light -> lighting, lamp -> lamps)
        partial = {w for w in q - overlap if any(x.startswith(w) or w.startswith(x) for x in words if len(x) > 3)}
        score = len(overlap) + 0.6 * len(partial)
        if score <= 0:
            continue
        score = score / (len(q) ** 0.5) + 0.05 * (_year_of(sid) or 0) / 2100
        scored.append((score, sid))
    scored.sort(reverse=True)
    return [{"standard_id": sid, "score": round(sc, 3)} for sc, sid in scored[:limit]]


# --- Which standards have indexed PDF content in Qdrant ------------------------
_INDEXED: dict[str, Optional[str]] = {}   # compact id -> qdrant standard_id
_INDEXED_READY = False


def _load_indexed_ids() -> None:
    global _INDEXED_READY
    ids: set[str] = set()
    try:
        try:
            _qdrant.create_payload_index(settings.QDRANT_COLLECTION, "standard_id", field_schema="keyword")
        except Exception:
            pass
        try:
            res = _qdrant.facet(settings.QDRANT_COLLECTION, key="standard_id", limit=100000, exact=True)
            ids = {str(h.value) for h in res.hits}
        except Exception as exc:
            log.info("facet unavailable (%s); scrolling standard ids", exc)
            offset = None
            while True:
                pts, offset = _qdrant.scroll(settings.QDRANT_COLLECTION, limit=2000, offset=offset,
                                             with_payload=["standard_id"], with_vectors=False)
                ids.update(str((p.payload or {}).get("standard_id")) for p in pts if (p.payload or {}).get("standard_id"))
                if offset is None:
                    break
        _INDEXED.clear()
        for qid in ids:
            _INDEXED[_compact_is(qid)] = qid
        _INDEXED_READY = True
        log.info("qdrant: %d standards have indexed content", len(ids))
    except Exception as exc:
        log.warning("could not load indexed standard ids: %s", exc)


def _qdrant_sid(sid: Optional[str]) -> Optional[str]:
    """Qdrant's standard_id for a catalogue standard, or None if not indexed."""
    if not sid:
        return None
    if not _INDEXED_READY:
        _load_indexed_ids()
    return _INDEXED.get(_compact_is(sid))


def _is_indexed(sid: str) -> bool:
    return _qdrant_sid(sid) is not None


def _catalogue_id_for_qdrant(qid: str) -> str:
    """Map a Qdrant standard_id back to the catalogue id (same standard, maybe different spelling)."""
    return _load_catalogue()["by_compact"].get(_compact_is(qid)) or normalize_is(qid)


LANG_NAMES = {
    "en": "English", "hi": "Hindi", "bn": "Bengali", "ta": "Tamil", "te": "Telugu", "mr": "Marathi",
    "gu": "Gujarati", "kn": "Kannada", "ml": "Malayalam", "pa": "Punjabi", "or": "Odia", "ur": "Urdu",
}


_SCRIPTS = [("hi", "\u0900", "\u097f"), ("bn", "\u0980", "\u09ff"), ("pa", "\u0a00", "\u0a7f"), ("gu", "\u0a80", "\u0aff"),
            ("or", "\u0b00", "\u0b7f"), ("ta", "\u0b80", "\u0bff"), ("te", "\u0c00", "\u0c7f"), ("kn", "\u0c80", "\u0cff"),
            ("ml", "\u0d00", "\u0d7f"), ("ur", "\u0600", "\u06ff")]
