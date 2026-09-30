"""BIS Inspector API (BIS standards intelligence for procurement).

Single-file FastAPI service: hybrid RAG over Qdrant, BIS catalogue graph in Memgraph,
users/chats/tenders/activity in MongoDB, tender LaTeX -> PDF.
"""
import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from neo4j import GraphDatabase
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings
from qdrant_client import QdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    Fusion,
    FusionQuery,
    MatchValue,
    Prefetch,
    SparseVector,
)

try:
    import pymupdf
except ImportError:
    import fitz as pymupdf

try:
    import bcrypt
    import jwt
    from pymongo import DESCENDING, MongoClient
    from pymongo.errors import DuplicateKeyError, PyMongoError
except ImportError:  # auth/persistence endpoints report 503 until installed
    bcrypt = jwt = MongoClient = None
    DESCENDING = -1
    DuplicateKeyError = PyMongoError = Exception

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
log = logging.getLogger("bis-api")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
GENERATED_DIR = BASE_DIR / "generated_tenders"
UPLOAD_DIR = BASE_DIR / "uploaded_tenders"
GENERATED_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(exist_ok=True)


class Settings(BaseSettings):
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_COLLECTION: str = "bis_chunks_hybrid"
    MEMGRAPH_URI: str = "bolt://localhost:7687"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:3001,http://127.0.0.1:3000"
    DENSE_MODEL: str = "BAAI/bge-m3"
    SPARSE_MODEL: str = "Qdrant/bm25"

    # LLM. Provider is detected from the key prefix (gsk_ = Groq, xai- = xAI, sk-or- = OpenRouter)
    # or from OPENAI_BASE_URL, so any OpenAI-compatible key works.
    OPENAI_BASE_URL: str = "https://openrouter.ai/api/v1"
    OPENAI_API_KEY: str = ""
    LLM_MODEL: str = "openai/gpt-oss-120b"
    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = ""
    XAI_API_KEY: str = ""
    XAI_MODEL: str = "grok-3-mini"
    LLM_PROVIDER: str = "auto"  # auto | groq | openrouter | xai

    MONGO_URI: str = "mongodb://localhost:27017"
    MONGO_DB: str = "bis_demo"
    JWT_SECRET: str = "bis-demo-secret-change-me"
    JWT_DAYS: int = 7

    TENDER_MAX_MB: int = 25
    TENDER_LLM_TIMEOUT_S: int = 90
    MEMGRAPH_TIMEOUT_S: int = 5
    CHAT_MAX_HISTORY: int = 12
    CHAT_CONTEXT_CHUNKS: int = 10
    CERT_DIR: str = "data/certificates"  # scraped BIS certification JSON files
    LATEX_COMPILER: str = ""   # optional explicit path to pdflatex/xelatex/tectonic
    LATEX_REMOTE: bool = False  # fallback: compile on texlive.net when no local engine exists
    COMPLIANCE_JSON: str = "data/compliance.json"
    REVISION_JSON: str = "data/revision.json"

    class Config:
        env_file = str(Path(__file__).resolve().parent / ".env")
        extra = "ignore"


settings = Settings()

_qdrant = QdrantClient(url=settings.QDRANT_URL, timeout=20)
_memgraph = GraphDatabase.driver(
    settings.MEMGRAPH_URI,
    auth=("", ""),
    connection_timeout=settings.MEMGRAPH_TIMEOUT_S,
)
_dense = None
_sparse = None
_MODEL_LOCK = threading.Lock()


def dense_model():
    global _dense
    if _dense is None:
        with _MODEL_LOCK:
            if _dense is None:
                from sentence_transformers import SentenceTransformer
                log.info("loading dense model %s", settings.DENSE_MODEL)
                _dense = SentenceTransformer(settings.DENSE_MODEL)
    return _dense


def sparse_model():
    global _sparse
    if _sparse is None:
        with _MODEL_LOCK:
            if _sparse is None:
                from fastembed import SparseTextEmbedding
                log.info("loading sparse model %s", settings.SPARSE_MODEL)
                _sparse = SparseTextEmbedding(model_name=settings.SPARSE_MODEL)
    return _sparse


app = FastAPI(title="BIS Inspector API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _warm_up():
    """Load catalogue, indexed-id map and embedding models in the background."""
    def work():
        _load_catalogue()
        _load_indexed_ids()
        try:
            dense_model()
            sparse_model()
            log.info("embedding models ready")
        except Exception as exc:
            log.warning("model warm-up failed: %s", exc)
    threading.Thread(target=work, daemon=True).start()


@app.exception_handler(Exception)
async def unhandled_exception_handler(request, exc):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_error", "detail": str(exc)[:500]},
    )


# -----------------------------------------------------------------------------
# Models
# -----------------------------------------------------------------------------
class SearchReq(BaseModel):
    query: str
    dept: Optional[str] = None
    kind: Optional[str] = None
    standard_id: Optional[str] = None
    limit: int = Field(default=10, ge=1, le=50)


class RecommendReq(BaseModel):
    description: str
    language: str = "en"
    top_k: int = Field(default=6, ge=1, le=12)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatReq(BaseModel):
    messages: list[ChatMessage]
    selected_standards: list[str] = Field(default_factory=list)
    language: str = "auto"  # "auto" answers in the language of the question
    session_id: Optional[str] = None


class TenderGenerateReq(BaseModel):
    title: str = "Technical Tender Specification"
    organization: str = "Procurement Department"
    buyer: str = ""
    reference_no: str = ""
    quantity: str = ""
    delivery_location: str = ""
    delivery_period: str = ""
    requirements: str = ""
    testing: str = ""
    certification: str = ""
    inspection: str = ""
    warranty: str = ""
    selected_standards: list[str] = Field(default_factory=list)
    language: str = "en"
    template: str = "government"
    draft_id: Optional[str] = None


class SignupReq(BaseModel):
    name: str
    email: str
    password: str = Field(min_length=6)
    organization: str = ""


class LoginReq(BaseModel):
    email: str
    password: str


class BasketReq(BaseModel):
    items: list[dict] = Field(default_factory=list)


class DraftReq(BaseModel):
    data: dict = Field(default_factory=dict)
    title: str = ""


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------


# --- IS number handling (single canonical form used everywhere) --------------
# Canonical form: "IS 1356 (Part 1):1972", "IS 10322 (Part 5/Sec 3):2012", "IS/ISO 9001:2015"
_IS_BODY = (
    r"\s*[/\-]?\s*(?:(?i:ISO|IEC)\s*[/\-]?\s*)?\d{2,6}"
    r"(?:\s*[\(\[]?\s*(?i:PART|PT)[\s_.\-]*\d+[A-Za-z]?"
    r"(?:\s*[/,]?\s*(?i:SEC(?:TION)?)[\s_.\-]*\d+)?\s*[\)\]]?)?"
    r"(?:\s*[:_]\s*\d{4})?"
)
IS_REGEX = re.compile(r"\b(?i:IS)" + _IS_BODY)          # lenient: user queries
IS_REGEX_STRICT = re.compile(r"\bIS" + _IS_BODY)         # strict: tender PDFs ("is 100 mm" is not a standard)

_IS_PARSE = re.compile(
    r"^IS\s*[/\-]?\s*(?:(?P<pre>ISO|IEC)\s*[/\-]?\s*)?(?P<num>\d{1,6})"
    r"(?:\s*[\(\[]?\s*(?:PART|PT)[\s.\-]*(?P<part>\d+[A-Z]?)"
    r"(?:\s*[/,]?\s*(?:SEC(?:TION)?)[\s.\-]*(?P<sec>\d+))?\s*[\)\]]?)?"
    r"(?:\s*[:\s]\s*(?P<year>\d{4}))?$",
    re.IGNORECASE,
)


def normalize_is(value: str) -> str:
    """Normalize any IS spelling to the canonical form.

    'IS 1356 (Part_1):1972', 'IS1356(PART1):1972', 'is 1356 (part 1) : 1972'
    all become 'IS 1356 (Part 1):1972'.
    """
    s = str(value or "").replace(" ", " ").replace("_", " ")
    s = re.sub(r"\s+", " ", s).strip()
    m = _IS_PARSE.match(s)
    if not m:
        s = re.sub(r"\s*:\s*", ":", s)
        return re.sub(r"^is\b\s*", "IS ", s, flags=re.I)
    out = (f"IS/{m['pre'].upper()} " if m["pre"] else "IS ") + m["num"]
    if m["part"]:
        out += f" (Part {m['part'].upper()}" + (f"/Sec {m['sec']}" if m["sec"] else "") + ")"
    if m["year"]:
        out += f":{m['year']}"
    return out


def _compact_is(value: str) -> str:
    s = normalize_is(value).upper().replace("SECTION", "SEC")
    return re.sub(r"[^A-Z0-9]", "", s)


def _base_is(value: str) -> str:
    """Canonical IS number without the year (edition-independent)."""
    return re.sub(r":\d{4}$", "", normalize_is(value))


def _year_of(value: str) -> Optional[int]:
    m = re.search(r":\s*(\d{4})\s*$", normalize_is(value))
    return int(m.group(1)) if m else None


# --- Standard type classification (from the title) ---------------------------
STANDARD_TYPES: list[tuple[str, str, list[str]]] = [
    ("test_method", "Test method", [
        r"\bmethods? (?:of|for) (?:\w+ )?(?:test|tests|testing|analysis|measurement|determination|evaluation|assessment)",
        r"\btest(?:ing)? (?:method|procedure|code)s?\b", r"\bdetermination of\b", r"\btests? (?:for|on|of)\b",
        r"\bmethods? of (?:sampling and )?test", r"\bmeasurement of\b", r"\bestimation of\b",
    ]),
    ("sampling", "Sampling", [r"\bsampling\b", r"\bsamples?\b"]),
    ("terminology", "Terminology", [r"\bglossary\b", r"\bterminolog", r"\bvocabulary\b", r"\bdefinitions?\b",
                                     r"\bterms\b", r"\bsymbols\b", r"\bnomenclature\b", r"\bclassification\b"]),
    ("code_of_practice", "Code of practice", [r"\bcode of (?:\w+ )?practice\b", r"\bguidelines?\b",
                                               r"\brecommendations? (?:for|on)\b", r"\bguide (?:for|to|on)\b", r"\bhandbook\b"]),
    ("safety", "Safety", [r"\bsafety\b", r"\bfire\b", r"\bhazard", r"\bprotective\b", r"\bsafe\b", r"\bpersonal protect"]),
    ("installation", "Installation & maintenance", [r"\binstallation\b", r"\bmaintenance\b", r"\berection\b",
                                                     r"\blaying\b", r"\bcommissioning\b", r"\binspection\b"]),
    ("design", "Design", [r"\bdesign\b", r"\bcriteria for\b", r"\bloads? for\b", r"\bstructural use\b"]),
    ("specification", "Product specification", [r"\bspecification\b", r"\brequirements?\b"]),
]
STANDARD_TYPE_LABELS = {k: label for k, label, _ in STANDARD_TYPES} | {"general": "General"}
_STANDARD_TYPE_RX = [(k, [re.compile(p, re.I) for p in pats]) for k, _, pats in STANDARD_TYPES]


def classify_standard(title: str) -> dict:
    """Tag a standard by what kind of document it is, based on its title.

    'Methods of test for ...' -> test_method, '... method of sampling' -> sampling, etc.
    Returns the primary type plus every tag that matched.
    """
    t = (title or "").strip()
    tags = [key for key, rxs in _STANDARD_TYPE_RX if any(rx.search(t) for rx in rxs)]
    # A plain product standard ("Haridra (Curcuma longa)") is a specification.
    primary = tags[0] if tags else ("specification" if t else "general")
    return {"type": primary, "type_label": STANDARD_TYPE_LABELS[primary], "tags": tags or [primary]}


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


def _detect_lang(text: str) -> str:
    counts = {code: sum(1 for ch in text if lo <= ch <= hi) for code, lo, hi in _SCRIPTS}
    code, n = max(counts.items(), key=lambda kv: kv[1])
    return code if n >= 3 else "en"


def _lang(code: str) -> str:
    return LANG_NAMES.get((code or "en").lower(), code or "English")


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("model did not return JSON")
    return json.loads(text[start : end + 1])


def _json_file(path_value: str) -> dict:
    candidate = Path(path_value) if path_value else None
    if candidate is None:
        return {}
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate
    if not candidate.exists():
        return {}
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        log.warning("could not read %s: %s", candidate, exc)
        return {}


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


# --- BIS certification data (scraped from bis.gov.in; data/certificates/*.json) ------
_CERT_INDEX: dict[tuple, list[dict]] = {}
_CERT_LOADED = False
_CERT_RX = re.compile(
    r"IS\s*(?:/\s*(?:IEC|ISO)\s*)?[\s:/-]*(?P<num>\d{1,6})"
    r"(?:[\s:(,-]*(?:Part|Pt)?[\s.:-]*(?P<part>\d+)(?:\s*(?:&|and)\s*\d+)?)?"
    r"(?:[\s:/),-]*(?:Sec(?:tion)?)[\s.:-]*(?P<sec>\d+))?",
    re.I,
)


def _cert_key(is_text: str) -> Optional[tuple]:
    """(number, part, section) — edition-independent key used to match certification lists."""
    t = str(is_text or "").replace("_", " ")
    m = _CERT_RX.search(t)
    if not m:
        return None
    part = m.group("part")
    # 'IS 1417: 2016' -> the digits after ':' are a year, not a part
    if part and len(part) == 4 and not re.search(r"Part|Pt|\(|-\s*\d", t[m.start("num"):m.start("part")], re.I):
        part = None
    # IEC style 'IS 302-2-76' -> part 2 sec 76
    iec = re.match(r"IS\s*(\d+)-(\d+)-(\d+)", t.strip(), re.I)
    if iec:
        return (iec.group(1), iec.group(2), iec.group(3))
    return (m.group("num"), part, m.group("sec") if part else None)


def _cert_dirs() -> list[Path]:
    dirs = []
    if settings.CERT_DIR:
        dirs.append(Path(settings.CERT_DIR) if Path(settings.CERT_DIR).is_absolute() else BASE_DIR / settings.CERT_DIR)
    dirs.append(DATA_DIR / "certificates")
    return [d for d in dirs if d.exists()]


def _load_certificates() -> None:
    global _CERT_LOADED
    if _CERT_LOADED:
        return
    _CERT_LOADED = True
    recs: list[tuple[str, dict]] = []
    for d in _cert_dirs()[:1]:
        for f in sorted(d.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception as exc:
                log.warning("cannot read %s: %s", f, exc)
                continue
            name = f.stem.lower()
            src = data.get("source_url")
            if "hallmark" in name:
                for x in data.get("standards", []):
                    recs.append((x.get("is_number"), {"scheme": "Hallmarking", "kind": "hallmarking", "mandatory": True,
                                                      "product": x.get("title"), "source_url": src}))
            elif "scheme1" in name:
                for c in data.get("categories", []):
                    cat = re.sub(r"\s+", " ", c.get("category") or "").strip()
                    denotified = "de-notified" in cat.lower() or "denotified" in cat.lower()
                    for x in c.get("products", []):
                        recs.append((x.get("is_number"), {"scheme": "Scheme-I (ISI Mark, compulsory)", "kind": "isi",
                                                          "mandatory": not denotified, "denotified": denotified,
                                                          "category": re.sub(r"\s*De-notified.*", "", cat, flags=re.I).strip(),
                                                          "product": x.get("product_name"), "source_url": src}))
            elif "scheme2" in name:
                for sec in data.get("sections", []):
                    for x in sec.get("products", []):
                        recs.append((x.get("is_number"), {"scheme": "Scheme-II (Compulsory Registration, CRS)", "kind": "crs",
                                                          "mandatory": True, "category": x.get("product_category"),
                                                          "product": x.get("title"), "order": (x.get("notification") or "")[:300],
                                                          "group": sec.get("section"), "source_url": src}))
            elif "schemeiv" in name:
                for x in data.get("products", []):
                    orders = "; ".join(o.get("name") for o in x.get("orders", []) if o.get("name"))
                    for ref in x.get("referenced_standards", []):
                        recs.append((ref.get("is_number"), {"scheme": "Scheme-IV (material certification)", "kind": "scheme4",
                                                            "mandatory": True, "product": x.get("product"),
                                                            "order": orders, "source_url": src}))
            elif "scheme_x" in name:
                for sec in data.get("sections", []):
                    for x in sec.get("products", []):
                        recs.append((x.get("indian_standards"), {"scheme": "Scheme-X (certification)", "kind": "scheme_x",
                                                                 "mandatory": True, "category": x.get("product_category"),
                                                                 "product": x.get("title_of_standard"),
                                                                 "requirement": x.get("specific_requirement"),
                                                                 "order": (x.get("notification") or "")[:300], "source_url": src}))
    for is_text, rec in recs:
        key = _cert_key(is_text)
        if not key:
            continue
        rec["listed_as"] = re.sub(r"\s+", " ", str(is_text)).strip()
        _CERT_INDEX.setdefault(key, []).append(rec)
        extra = re.search(r"Part\s*\d+\s*(?:&|and)\s*(\d+)", str(is_text), re.I)
        if extra:
            _CERT_INDEX.setdefault((key[0], extra.group(1), None), []).append(rec)
    log.info("certification data: %d records, %d standards", len(recs), len(_CERT_INDEX))


def _compliance_records(sid: str) -> list[dict]:
    _load_certificates()
    key = _cert_key(normalize_is(sid))
    if not key:
        return []
    num, part, sec = key
    for k in [(num, part, sec), (num, part, None), (num, None, None)]:
        if k in _CERT_INDEX:
            return _CERT_INDEX[k]
    return []


def _compliance_record(sid: str) -> Optional[dict]:
    recs = _compliance_records(sid)
    if not recs:
        return None
    active = [r for r in recs if r.get("mandatory")]
    kinds = {r["kind"] for r in active}
    primary = (active or recs)[0]
    return {
        "product": primary.get("product"),
        "bis_certification": {"scheme": primary["scheme"], "mandatory": bool(active), "order": primary.get("order")},
        "crs": "crs" in kinds,
        "hallmarking": "hallmarking" in kinds,
        "denotified": bool(recs) and not active,
        "schemes": sorted({r["scheme"] for r in recs}),
        "records": recs[:12],
    }


def _compliance_summary(sid: str) -> dict:
    rec = _compliance_record(sid)
    if not rec:
        return {"available": False}
    return {"available": True, "bis_certification": rec["bis_certification"], "crs": rec["crs"],
            "hallmarking": rec["hallmarking"], "mandatory": rec["bis_certification"]["mandatory"],
            "denotified": rec["denotified"], "schemes": rec["schemes"]}


def data_is_demo(path_value: str) -> bool:
    return bool(_json_file(path_value).get("_demo"))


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


def _qdrant_filter(standard_id: Optional[str] = None, dept: Optional[str] = None, kind: Optional[str] = None) -> Optional[Filter]:
    must = []
    if standard_id:
        must.append(FieldCondition(key="standard_id", match=MatchValue(value=standard_id)))
    if dept:
        must.append(FieldCondition(key="dept", match=MatchValue(value=dept)))
    if kind:
        must.append(FieldCondition(key="kind", match=MatchValue(value=kind)))
    return Filter(must=must) if must else None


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


# -----------------------------------------------------------------------------
# MongoDB (users, chat sessions, messages, projects, tenders, activity, searches)
# PDFs are never stored in Mongo; only their file paths.
# -----------------------------------------------------------------------------
_mongo_db = None
_MONGO_LOCK = threading.Lock()
_MONGO_FAIL = {"t": 0.0, "err": ""}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def mdb():
    """Mongo database handle. Raises 503 if Mongo/pymongo is unavailable."""
    global _mongo_db
    if MongoClient is None:
        raise HTTPException(503, "Persistence unavailable: install pymongo, bcrypt and pyjwt.")
    if _mongo_db is None and time.time() - _MONGO_FAIL["t"] < 15:
        raise HTTPException(503, f"MongoDB unavailable: {_MONGO_FAIL['err']}")
    if _mongo_db is None:
        with _MONGO_LOCK:
            if _mongo_db is None:
                try:
                    client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=2500)
                    client.admin.command("ping")
                    db = client[settings.MONGO_DB]
                    db.users.create_index("email", unique=True)
                    db.chat_sessions.create_index([("user_id", 1), ("updated_at", -1)])
                    db.messages.create_index([("session_id", 1), ("created_at", 1)])
                    db.tenders.create_index([("user_id", 1), ("created_at", -1)])
                    db.projects.create_index([("user_id", 1), ("updated_at", -1)])
                    db.activity.create_index([("user_id", 1), ("created_at", -1)])
                    db.searches.create_index([("user_id", 1), ("created_at", -1)])
                    _mongo_db = db
                except Exception as exc:
                    _MONGO_FAIL.update(t=time.time(), err=str(exc)[:120])
                    raise HTTPException(503, f"MongoDB unavailable: {exc}")
    return _mongo_db


def _mongo_try(fn, default=None):
    """Run a best-effort persistence call; never break the main request."""
    try:
        return fn(mdb())
    except HTTPException:
        return default
    except Exception as exc:
        log.warning("mongo write failed: %s", exc)
        return default


def _clean_doc(doc: Optional[dict]) -> Optional[dict]:
    if not doc:
        return doc
    out = {}
    for k, v in doc.items():
        if k == "_id":
            out["id"] = str(v)
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def _public_user(u: dict) -> dict:
    return {"id": u["_id"], "name": u.get("name", ""), "email": u["email"],
            "organization": u.get("organization", ""), "created_at": u["created_at"].isoformat() if isinstance(u.get("created_at"), datetime) else u.get("created_at")}


def _make_token(user: dict) -> str:
    payload = {"sub": user["_id"], "tv": user.get("token_version", 0),
               "exp": _now() + timedelta(days=settings.JWT_DAYS)}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def current_user_optional(authorization: Optional[str] = Header(default=None)) -> Optional[dict]:
    if not authorization or not authorization.lower().startswith("bearer ") or jwt is None:
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None
    try:
        user = mdb().users.find_one({"_id": payload.get("sub")})
    except HTTPException:
        return None
    if not user or user.get("token_version", 0) != payload.get("tv", 0):
        return None
    return user


def current_user(user: Optional[dict] = Depends(current_user_optional)) -> dict:
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


def log_activity(user: Optional[dict], kind: str, label: str, ref: Optional[str] = None, meta: Optional[dict] = None):
    if not user:
        return
    recent = _mongo_try(lambda db: db.activity.find_one({
        "user_id": user["_id"], "kind": kind, "label": label[:200], "created_at": {"$gte": _now() - timedelta(seconds=60)}}))
    if recent:
        return
    _mongo_try(lambda db: db.activity.insert_one({
        "user_id": user["_id"], "kind": kind, "label": label[:200], "ref": ref,
        "meta": meta or {}, "created_at": _now(),
    }))


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()


# -----------------------------------------------------------------------------
# Prompts
# -----------------------------------------------------------------------------
SYSTEM_CHAT = """You are the BIS Procurement Assistant for Indian public procurement officers.
Ground every statement in the supplied BIS catalogue facts and retrieved standard excerpts.

Rules:
- Never invent an IS number, clause, test value, certification requirement or revision.
- When you use an excerpt, cite it inline like (IS 18082:2022, cl. 4.2, p. 3).
- A standard marked CATALOGUE ONLY is known by number and title, but its full text is not indexed yet:
  say "the detailed indexed document is not available yet" and do not describe its clauses.
- If evidence is insufficient, say clearly what needs verification.
- Format with GitHub Markdown: short paragraphs, bullet lists, and a table when comparing standards.
  Never use HTML tags (no <br>); keep each table cell to one short line.
- Be concise (under about 250 words) unless the user asks for detail.
- The recommended standards are shown to the user as selectable cards, so refer to them by IS number
  rather than repeating every detail.
- Write the entire answer in {language}. Keep IS numbers and units in Latin script.
"""

RECO_PROMPT = """You rank candidate Indian Standards for a procurement requirement.
Use ONLY the supplied candidates; never invent an IS number.
Select every candidate that is genuinely useful for this procurement: the product specification first,
then its test methods, sampling, terminology, code of practice / installation and safety standards when they apply.
Leave out candidates that are unrelated to the requirement, even if they appear in the list.
Write each "reason" in {language}: one or two specific sentences on why it applies.
"matches" lists 2-4 very short labels (2-4 words each, in {language}) naming what matches,
e.g. "Product scope", "Intended application", "Test requirements", "Sampling procedure", "Material grade".
Return JSON only:
{{"recommendations":[{{"is_number":"<exact id from candidates>","confidence":0.0,"reason":"...","matches":["..."],"matched_section":"..."}}]}}
If nothing is suitable, return {{"recommendations":[]}}.
"""

TENDER_GENERATE_PROMPT = """You are drafting the technical specification section of an Indian government tender.
Use only the supplied procurement inputs and the evidence excerpts from Indian Standards.
Do not invent standards, test values, or legal mandates. Where an input is missing, write
'To be specified by the procuring authority'. Reference IS numbers exactly as supplied.
Use plain formal English. Within a body, use short paragraphs; lines starting with "- " become bullets.

Return JSON only with this schema:
{{
  "summary":"two-sentence procurement summary",
  "sections":[
    {{"heading":"Scope of Supply","body":"..."}},
    {{"heading":"Technical Requirements","body":"..."}},
    {{"heading":"Applicable Indian Standards","body":"..."}},
    {{"heading":"Testing Requirements","body":"..."}},
    {{"heading":"Inspection","body":"..."}},
    {{"heading":"Certification and Compliance","body":"..."}},
    {{"heading":"Marking, Packing and Documentation","body":"..."}},
    {{"heading":"Delivery and Installation","body":"..."}},
    {{"heading":"Acceptance Criteria","body":"..."}},
    {{"heading":"Warranty","body":"..."}}
  ]
}}
"""

TENDER_ANALYZE_PROMPT = """You are reviewing a procurement tender document for technical completeness.
Do not invent facts; quote or paraphrase the tender. Return JSON only:
{{"product":"what is being procured, in a few words",
  "requirements":["up to 12 key technical requirements stated in the tender"],
  "ambiguities":[{{"clause":"short quote or clause reference","issue":"why it is ambiguous or unenforceable","suggestion":"how to make it specific"}}],
  "incomplete":[{{"area":"e.g. testing, sampling, acceptance criteria, warranty, certification, quantity, delivery","issue":"what is missing"}}]
}}
Give at most 8 ambiguities and 8 incomplete items.
"""

TRANSLATE_PROMPT = """Translate the user's procurement query into concise English search keywords and a short English sentence.
Keep IS numbers unchanged. Return only the English text, nothing else."""


def _clean_llm_base_url(url: str) -> str:
    """Strip any endpoint suffix so '/chat/completions' is appended exactly once."""
    url = (url or "").strip().rstrip("/")
    suffixes = ("/chat/completions", "/completions", "/responses")
    changed = True
    while changed:
        changed = False
        for suffix in suffixes:
            if url.lower().endswith(suffix):
                url = url[: -len(suffix)].rstrip("/")
                changed = True
    return url


def _chat_endpoint(base_url: str) -> str:
    return _clean_llm_base_url(base_url) + "/chat/completions"


def _detect_provider(key: str, base: str = "") -> tuple[str, str]:
    k, b = (key or "").strip(), (base or "").lower()
    if k.startswith("gsk_") or "groq.com" in b:
        return "groq", "https://api.groq.com/openai/v1"
    if k.startswith("xai-") or "api.x.ai" in b:
        return "xai", "https://api.x.ai/v1"
    if k.startswith("sk-or-") or "openrouter.ai" in b:
        return "openrouter", "https://openrouter.ai/api/v1"
    return "openai-compatible", _clean_llm_base_url(base) or "https://api.openai.com/v1"


def _llm_candidates() -> list[tuple[str, str, str, str]]:
    """(provider, key, base_url, model) in preference order, deduplicated by key."""
    raw = [
        (settings.OPENROUTER_API_KEY, settings.OPENROUTER_MODEL or settings.LLM_MODEL, "openrouter.ai"),
        (settings.XAI_API_KEY, settings.XAI_MODEL, "api.x.ai"),
        (settings.OPENAI_API_KEY, settings.LLM_MODEL, settings.OPENAI_BASE_URL),
    ]
    out, seen = [], set()
    for key, model, base_hint in raw:
        key = (key or "").strip()
        if not key or key in seen:
            continue
        seen.add(key)
        provider, base = _detect_provider(key, base_hint)
        if provider == "xai" and not model.startswith("grok"):
            model = settings.XAI_MODEL
        out.append((provider, key, base, model))
    pref = settings.LLM_PROVIDER.lower().strip()
    if pref != "auto":
        out.sort(key=lambda c: 0 if c[0] == pref else 1)
    return out


def _call_llm(messages: list[dict], max_tokens: int = 1800, timeout: int = 90, json_mode: bool = False):
    last_error = None
    for provider, key, base_url, model in _llm_candidates():
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        if provider == "openrouter":
            headers["HTTP-Referer"] = "http://localhost:3000"
            headers["X-Title"] = "BIS Inspector"
        body: dict[str, Any] = {"model": model, "messages": messages, "temperature": 0.15, "max_tokens": max_tokens}
        if provider == "groq" and "gpt-oss" in model:
            body["reasoning_effort"] = "low"
        if json_mode and provider in {"groq", "openai-compatible", "openrouter"}:
            body["response_format"] = {"type": "json_object"}
        endpoint = _chat_endpoint(base_url)
        try:
            with httpx.Client(timeout=timeout) as client:
                log.info("LLM request provider=%s model=%s endpoint=%s", provider, model, endpoint)
                response = client.post(endpoint, headers=headers, json=body)
                if response.status_code == 400 and "response_format" in body:
                    body.pop("response_format")
                    response = client.post(endpoint, headers=headers, json=body)
            if response.status_code == 200:
                return response, provider, model
            last_error = f"{provider} {response.status_code}: {response.text[:250]}"
            log.warning("LLM error %s", last_error)
        except Exception as exc:
            last_error = f"{provider}: {exc}"
            log.warning("LLM error %s", last_error)
    raise RuntimeError(last_error or "No LLM API key configured")


def _llm_text(response) -> str:
    return (response.json()["choices"][0]["message"].get("content") or "").strip()


def _llm_available() -> bool:
    return bool(_llm_candidates())


@app.get("/")
def root():
    return {"service": "bis-api", "version": "2.0.0", "docs": "/docs"}


@app.get("/health")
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
    out["services"]["models_ready"] = _dense is not None and _sparse is not None
    engine, kind = _find_latex()
    out["services"]["latex"] = {"ok": bool(engine) or settings.LATEX_REMOTE, "engine": engine or ("texlive.net" if settings.LATEX_REMOTE else None)}
    return out


@app.get("/metadata")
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
    if not _INDEXED_READY:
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


@app.get("/resolve")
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


@app.post("/search")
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


@app.post("/recommend")
async def recommend(req: RecommendReq, user: Optional[dict] = Depends(current_user_optional)):
    out = await _recommend_core(req.description, req.language, req.top_k)
    _log_search(user, req.description, "recommend", [x["is_number"] for x in out["recommendations"]])
    log_activity(user, "recommend", f"Recommendations for: {req.description[:80]}")
    return out


# -----------------------------------------------------------------------------
# Chat (persisted per user when signed in)
# -----------------------------------------------------------------------------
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


def _session_for(user: dict, session_id: Optional[str], first_message: str, language: str) -> str:
    db = mdb()
    if session_id and db.chat_sessions.find_one({"_id": session_id, "user_id": user["_id"]}):
        return session_id
    sid = uuid.uuid4().hex[:16]
    title = re.sub(r"\s+", " ", first_message).strip()[:70]
    db.chat_sessions.insert_one({"_id": sid, "user_id": user["_id"], "title": title or "New chat",
                                 "language": language, "created_at": _now(), "updated_at": _now(),
                                 "message_count": 0})
    log_activity(user, "chat", f"Started chat: {title}", sid)
    return sid


@app.post("/chat")
async def chat(req: ChatReq, user: Optional[dict] = Depends(current_user_optional)):
    messages = req.messages[-settings.CHAT_MAX_HISTORY:]
    user_message = next((m.content for m in reversed(messages) if m.role == "user"), "")
    if not user_message.strip():
        raise HTTPException(400, "A user message is required.")
    if (req.language or "auto") == "auto":
        req.language = _detect_lang(user_message)

    detected, not_found = _detect_is(user_message)
    selected = [x for x in ((_standard_lookup(s) or None) for s in req.selected_standards[:8]) if x]
    # Basket standards are only used as retrieval focus when the user refers to them.
    refers_to_basket = re.search(r"\b(these|this|selected|basket|above|them|those|it)\b|इन|ये|उन", user_message, re.I)
    focus = detected or (selected if refers_to_basket else [])

    notices = []
    for sid in detected:
        info = _std_info(sid)
        if not info["indexed"]:
            notices.append({"is_number": sid, "title": info.get("title", ""), "status": "catalogue_only",
                            "message": "Listed in the BIS catalogue; the detailed indexed document is not available yet."})
    for n in not_found:
        notices.append({"is_number": n, "status": "not_found", "message": "Not found in the BIS catalogue loaded in this system."})

    rec = await _recommend_core(user_message, req.language, 6)
    recommendations = rec["recommendations"]
    context_hits = await asyncio.to_thread(_retrieve_chat_context, rec.get("query_en") or user_message, focus)

    catalogue_lines = []
    for r in recommendations:
        catalogue_lines.append(f"- {r['is_number']} | {r['title']} | {r['type_label']} | "
                               f"{'INDEXED' if r['indexed'] else 'CATALOGUE ONLY'}")
    for n in notices:
        catalogue_lines.append(f"- {n['is_number']} | {n.get('title','')} | "
                               f"{'CATALOGUE ONLY' if n['status']=='catalogue_only' else 'NOT IN CATALOGUE'}")

    answer, provider, model, warning = "", None, None, rec.get("warning")
    if _llm_available():
        system = (SYSTEM_CHAT.replace("{language}", _lang(req.language))
                  + ("\nStandards already in the user's tender basket (mention them only if relevant to this question): "
                     + ", ".join(selected) if selected else "")
                  + "\n\nRecommended / referenced standards (shown to user as cards):\n" + ("\n".join(catalogue_lines) or "none")
                  + "\n\nRetrieved evidence:\n" + _format_context(context_hits))
        history = [{"role": m.role, "content": m.content} for m in messages if m.role in {"user", "assistant"}]
        lang_rule = [] if req.language == "en" else [{"role": "system", "content":
                     f"Reply entirely in {_lang(req.language)} (use {_lang(req.language)} script for all prose and table text); "
                     "keep only IS numbers, units and standard titles in Latin script."}]
        try:
            response, provider, model = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": system}] + history + lang_rule, 2200, settings.TENDER_LLM_TIMEOUT_S)
            answer = _llm_text(response)
        except Exception as exc:
            warning = f"Model response unavailable: {exc}"
    if not answer:
        if recommendations:
            answer = "These standards match your requirement:\n\n" + "\n".join(
                f"- **{x['is_number']}** — {x['title']}" for x in recommendations)
        else:
            answer = "I could not find a supported answer in the current BIS index. Try an IS number or a more specific product description."

    relevant = {r["is_number"] for r in recommendations} | set(focus)
    citations = [_evidence(h) | {"standard_id": h["standard_id"]} for h in context_hits
                 if h["standard_id"] in relevant][:8]
    session_id = None
    if user:
        try:
            session_id = _session_for(user, req.session_id, user_message, req.language)
            db = mdb()
            db.messages.insert_many([
                {"session_id": session_id, "user_id": user["_id"], "role": "user", "content": user_message,
                 "created_at": _now()},
                {"session_id": session_id, "user_id": user["_id"], "role": "assistant", "content": answer,
                 "recommendations": recommendations, "citations": citations, "notices": notices,
                 "created_at": _now() + timedelta(milliseconds=1)},
            ])
            db.chat_sessions.update_one({"_id": session_id}, {"$set": {"updated_at": _now(), "language": req.language},
                                                              "$inc": {"message_count": 2}})
        except Exception as exc:
            log.warning("chat persistence failed: %s", getattr(exc, "detail", exc))
        _log_search(user, user_message, "chat", [x["is_number"] for x in recommendations])

    return {"answer": answer, "recommendations": recommendations, "citations": citations, "notices": notices,
            "selected_standards": selected, "session_id": session_id, "language": req.language,
            "provider": provider, "model": model, "warning": warning}


# -----------------------------------------------------------------------------
# Standards / graph
# -----------------------------------------------------------------------------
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


@app.get("/compare")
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


@app.get("/standards/{is_number:path}/candidates")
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


@app.get("/standards/{is_number:path}/referrals")
def get_referrals(is_number: str):
    sid = _resolve_or_404(is_number)
    rel = _related_bulk([sid], per=100)[sid]
    return {"referred_to": [r for r in rel if r["relation"] == "Normative reference"],
            "referred_by": [r for r in rel if r["relation"] == "Referenced by"],
            "other": [r for r in rel if r["relation"] not in {"Normative reference", "Referenced by"}]}


@app.get("/standards/{is_number:path}/compliance")
def get_compliance(is_number: str):
    sid = _standard_lookup(is_number) or normalize_is(is_number)
    record = _compliance_record(sid)
    if record is None:
        return {"is_number": sid, "available": False,
                "status": "Not listed under any BIS compulsory certification scheme",
                "note": "Checked against Scheme-I (ISI), Scheme-II (CRS), Scheme-IV, Scheme-X and Hallmarking lists. "
                        "Voluntary BIS certification may still be available."}
    return {"is_number": sid, "available": True, "demo": False, "data": record}


@app.get("/standards/{is_number:path}/revision")
def get_revision(is_number: str):
    sid = _standard_lookup(is_number) or normalize_is(is_number)
    editions = _editions(sid)
    record = _find_in_mapping(_json_file(settings.REVISION_JSON), sid) if settings.REVISION_JSON else None
    latest = editions[0] if editions else sid
    status = "Current" if sid == latest else "Superseded by a later edition"
    out = {"is_number": sid, "latest_edition": latest, "editions": editions,
           "status": status, "is_latest": sid == latest, "available": bool(record) or len(editions) > 1}
    if isinstance(record, dict):
        out["data"] = record
        out["status"] = record.get("status") or status
        out["demo"] = bool(record.get("demo") or data_is_demo(settings.REVISION_JSON))
    return out


def _std_node(sid: str, focus: bool = False, relation: str = "") -> dict:
    info = _std_info(sid)
    return {"id": sid, "label": sid, "title": info.get("title", ""), "kind": "standard",
            "std_type": info["type"], "std_type_label": info["type_label"], "indexed": info["indexed"],
            "focus": focus, "relation": relation, "dept": info.get("dept"), "committee": info.get("committee")}


@app.get("/graph/standard/{is_number:path}/neighbors")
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


@app.get("/standards/{is_number:path}")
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


@app.get("/departments")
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


@app.get("/departments/{alias}/committees")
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


@app.get("/committees/{code}/standards")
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


@app.get("/graph/committee/{code}")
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


@app.get("/graph/department/{alias}")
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


@app.get("/graph/classification")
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


# -----------------------------------------------------------------------------
# Auth
# -----------------------------------------------------------------------------
@app.post("/auth/signup")
def auth_signup(req: SignupReq):
    email = _normalize_email(req.email)
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(400, "Enter a valid email address.")
    db = mdb()
    user = {"_id": uuid.uuid4().hex[:16], "name": req.name.strip() or email.split("@")[0], "email": email,
            "organization": req.organization.strip(),
            "password_hash": bcrypt.hashpw(req.password.encode(), bcrypt.gensalt()).decode(),
            "token_version": 0, "basket": [], "created_at": _now()}
    try:
        db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "An account with this email already exists. Please sign in.")
    log_activity(user, "auth", "Account created")
    return {"token": _make_token(user), "user": _public_user(user)}


@app.post("/auth/login")
def auth_login(req: LoginReq):
    db = mdb()
    user = db.users.find_one({"email": _normalize_email(req.email)})
    if not user or not bcrypt.checkpw(req.password.encode(), user["password_hash"].encode()):
        raise HTTPException(401, "Incorrect email or password.")
    log_activity(user, "auth", "Signed in")
    return {"token": _make_token(user), "user": _public_user(user)}


@app.post("/auth/logout")
def auth_logout(user: dict = Depends(current_user)):
    mdb().users.update_one({"_id": user["_id"]}, {"$inc": {"token_version": 1}})
    log_activity(user, "auth", "Signed out")
    return {"ok": True}


@app.get("/auth/me")
def auth_me(user: dict = Depends(current_user)):
    return {"user": _public_user(user)}


# -----------------------------------------------------------------------------
# Dashboard, chats, basket, drafts, activity
# -----------------------------------------------------------------------------
@app.get("/dashboard")
def dashboard(user: dict = Depends(current_user)):
    db, uid = mdb(), user["_id"]
    chats = [_clean_doc(x) for x in db.chat_sessions.find({"user_id": uid}).sort("updated_at", DESCENDING).limit(6)]
    tenders = [_clean_doc(x) for x in db.tenders.find(
        {"user_id": uid, "kind": "generated"},
        {"latex": 0, "generated": 0, "evidence": 0}).sort("created_at", DESCENDING).limit(6)]
    analyses = [_clean_doc(x) for x in db.tenders.find(
        {"user_id": uid, "kind": "analysis"},
        {"filename": 1, "summary": 1, "created_at": 1, "tender_id": 1, "product": 1}).sort("created_at", DESCENDING).limit(5)]
    drafts = [_clean_doc(x) for x in db.projects.find({"user_id": uid, "kind": "draft"}).sort("updated_at", DESCENDING).limit(5)]
    searches = [_clean_doc(x) for x in db.searches.find({"user_id": uid}).sort("created_at", DESCENDING).limit(8)]
    viewed, recent_standards = set(), []
    for a in db.activity.find({"user_id": uid, "kind": {"$in": ["view_standard", "basket_add"]}}).sort("created_at", DESCENDING).limit(40):
        if a.get("ref") and a["ref"] not in viewed:
            viewed.add(a["ref"])
            info = _std_info(a["ref"])
            recent_standards.append({"is_number": a["ref"], "title": info.get("title", ""),
                                     "type": info["type"], "type_label": info["type_label"], "indexed": info["indexed"]})
        if len(recent_standards) >= 8:
            break
    activity = [_clean_doc(x) for x in db.activity.find({"user_id": uid}).sort("created_at", DESCENDING).limit(12)]
    fresh = db.users.find_one({"_id": uid}) or user
    return {
        "user": _public_user(fresh), "chats": chats, "tenders": tenders, "analyses": analyses, "drafts": drafts,
        "searches": searches, "recent_standards": recent_standards, "activity": activity,
        "basket": fresh.get("basket", []),
        "counts": {"chats": db.chat_sessions.count_documents({"user_id": uid}),
                   "tenders": db.tenders.count_documents({"user_id": uid, "kind": "generated"}),
                   "analyses": db.tenders.count_documents({"user_id": uid, "kind": "analysis"}),
                   "searches": db.searches.count_documents({"user_id": uid})},
    }


@app.get("/chats")
def chats_list(user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().chat_sessions.find({"user_id": user["_id"]}).sort("updated_at", DESCENDING).limit(50)]


@app.get("/chats/{session_id}")
def chats_get(session_id: str, user: dict = Depends(current_user)):
    db = mdb()
    session = db.chat_sessions.find_one({"_id": session_id, "user_id": user["_id"]})
    if not session:
        raise HTTPException(404, "Chat not found.")
    msgs = [_clean_doc(m) for m in db.messages.find({"session_id": session_id}).sort("created_at", 1)]
    return {"session": _clean_doc(session), "messages": msgs}


@app.delete("/chats/{session_id}")
def chats_delete(session_id: str, user: dict = Depends(current_user)):
    db = mdb()
    res = db.chat_sessions.delete_one({"_id": session_id, "user_id": user["_id"]})
    if res.deleted_count:
        db.messages.delete_many({"session_id": session_id})
    return {"ok": bool(res.deleted_count)}


_BASKET_FIELDS = ("is_number", "title", "type", "type_label", "year", "indexed", "reason", "dept", "committee",
                  "confidence", "matched_section", "latest_edition")


@app.get("/basket")
def basket_get(user: dict = Depends(current_user)):
    fresh = mdb().users.find_one({"_id": user["_id"]}) or {}
    return {"items": fresh.get("basket", [])}


@app.put("/basket")
def basket_put(req: BasketReq, user: dict = Depends(current_user)):
    items, seen = [], set()
    for it in req.items[:30]:
        sid = it.get("is_number")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        items.append({k: it.get(k) for k in _BASKET_FIELDS if k in it})
    db = mdb()
    before = {x.get("is_number") for x in (db.users.find_one({"_id": user["_id"]}) or {}).get("basket", [])}
    db.users.update_one({"_id": user["_id"]}, {"$set": {"basket": items}})
    for sid in seen - before:
        log_activity(user, "basket_add", f"Added {sid} to tender basket", sid)
    for sid in before - seen:
        log_activity(user, "basket_remove", f"Removed {sid} from tender basket", sid)
    return {"items": items}


@app.get("/projects")
def projects_list(user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().projects.find({"user_id": user["_id"]}).sort("updated_at", DESCENDING).limit(30)]


@app.get("/projects/{project_id}")
def projects_get(project_id: str, user: dict = Depends(current_user)):
    doc = mdb().projects.find_one({"_id": project_id, "user_id": user["_id"]})
    if not doc:
        raise HTTPException(404, "Draft not found.")
    return _clean_doc(doc)


@app.put("/projects/{project_id}")
def projects_put(project_id: str, req: DraftReq, user: dict = Depends(current_user)):
    db = mdb()
    existing = db.projects.find_one({"_id": project_id, "user_id": user["_id"]})
    title = req.title or req.data.get("title") or "Untitled tender draft"
    db.projects.update_one(
        {"_id": project_id, "user_id": user["_id"]},
        {"$set": {"kind": "draft", "title": title, "data": req.data, "updated_at": _now()},
         "$setOnInsert": {"created_at": _now()}},
        upsert=True)
    if not existing:
        log_activity(user, "draft", f"Started tender draft: {title}", project_id)
    return {"id": project_id, "title": title}


@app.delete("/projects/{project_id}")
def projects_delete(project_id: str, user: dict = Depends(current_user)):
    return {"ok": bool(mdb().projects.delete_one({"_id": project_id, "user_id": user["_id"]}).deleted_count)}


@app.get("/activity")
def activity_list(limit: int = 50, user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().activity.find({"user_id": user["_id"]}).sort("created_at", DESCENDING).limit(min(limit, 200))]


# -----------------------------------------------------------------------------
# Tender storage (memory cache + Mongo). PDFs live on disk.
# -----------------------------------------------------------------------------
TENDER_STORE: dict[str, dict] = {}


def _save_tender(record: dict, user: Optional[dict]):
    TENDER_STORE[record["tender_id"]] = record
    doc = {k: v for k, v in record.items()} | {"_id": record["tender_id"], "user_id": user["_id"] if user else None,
                                                "created_at": _now()}
    _mongo_try(lambda db: db.tenders.replace_one({"_id": record["tender_id"]}, doc, upsert=True))


def _load_tender(tender_id: str) -> Optional[dict]:
    rec = TENDER_STORE.get(tender_id)
    if rec:
        return rec
    doc = _mongo_try(lambda db: db.tenders.find_one({"_id": tender_id}))
    if doc:
        rec = _clean_doc(doc)
        rec.pop("id", None)
        TENDER_STORE[tender_id] = rec
    return rec


@app.get("/tenders")
def tenders_list(kind: str = "generated", user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().tenders.find(
        {"user_id": user["_id"], "kind": kind}, {"latex": 0, "evidence": 0}).sort("created_at", DESCENDING).limit(50)]


# -----------------------------------------------------------------------------
# Tender analysis
# -----------------------------------------------------------------------------
def extract_pdf_text(path: Path):
    doc = pymupdf.open(path)
    try:
        text = "\n".join(page.get_text("text") for page in doc)
        pages = len(doc)
    finally:
        doc.close()
    return text, pages


def extract_mentioned_is(text: str) -> list[dict]:
    found: dict[str, dict] = {}
    for match in IS_REGEX_STRICT.finditer(text or ""):
        raw = match.group(0)
        norm = normalize_is(raw)
        if norm not in found:
            start = max(0, match.start() - 120)
            context = re.sub(r"\s+", " ", text[start: match.end() + 120]).strip()
            found[norm] = {"is_number": norm, "raw": raw, "occurrences": 0, "context": context}
        found[norm]["occurrences"] += 1
    return sorted(found.values(), key=lambda x: -x["occurrences"])


def _flatten(items) -> list:
    """LLMs sometimes nest lists or return stringified dicts; normalise to a flat list of dicts/strings."""
    out = []
    for x in items if isinstance(items, list) else [items]:
        if isinstance(x, list):
            out.extend(_flatten(x))
        elif isinstance(x, str) and x.strip().startswith(("{", "[")):
            try:
                import ast
                out.extend(_flatten(ast.literal_eval(x.strip())))
            except Exception:
                out.append(x)
        elif x:
            out.append(x)
    return out


def _same_number_variants(is_number: str, limit: int = 6) -> list[str]:
    """Catalogue standards sharing the IS number (other parts/editions), e.g. IS 516:1959 -> IS 516 (Part 1/Sec 1):2021."""
    m = re.match(r"IS(?:/\w+)? (\d+)", normalize_is(is_number))
    if not m:
        return []
    num = m.group(1)
    rx = re.compile(rf"^IS(?:/\w+)? {num}(?:\D|$)")
    hits = [sid for sid in _load_catalogue()["info"] if rx.match(sid)]
    hits.sort(key=lambda x: -(_year_of(x) or 0))
    return hits[:limit]


COVERAGE_ROWS = [
    # key, requirement label, standard types that satisfy it, tender keywords, evidence query
    ("spec", "Product specification", {"specification"}, r"conform(?:ing)? to|specification|grade", "requirements"),
    ("sampling", "Sampling", {"sampling"}, r"sampl", "sampling"),
    ("testing", "Testing / test methods", {"test_method"}, r"\btest", "methods of test"),
    ("practice", "Design / code of practice", {"code_of_practice", "design", "installation"}, r"code of practice|design|installation", "code of practice"),
    ("marking", "Packing & marking", set(), r"pack(?:ing|ed)|marking|label", "packing marking"),
    ("certification", "Certification (BIS / CRS)", set(), r"BIS (?:licen[cs]e|certif)|ISI mark|certif|CRS|registration", ""),
    ("inspection", "Inspection & acceptance", set(), r"inspect|acceptance|accept", ""),
    ("warranty", "Warranty / defect liability", set(), r"warrant|guarantee|defect liability|defects", ""),
    ("delivery", "Delivery schedule", set(), r"deliver", ""),
]
_VAGUE = re.compile(r"as (?:and when )?required|if any|where necessary|reasonable|reputed|good quality|as per (?:the )?engineer|properly|adequate", re.I)


def _tender_clause(text: str, pattern: str) -> Optional[str]:
    """Matching tender sentence; a vague one is preferred so weak wording gets surfaced."""
    hits = [re.sub(r"\s+", " ", sent).strip()[:220] for sent in re.split(r"(?<=[.;])\s+|\n{2,}", text) if re.search(pattern, sent, re.I)]
    if not hits:
        return None
    return next((h for h in hits if _VAGUE.search(h)), hits[0])


def _coverage_matrix(text: str, referenced: list[dict], suggestions: list[dict]) -> list[dict]:
    """Requirement -> standard -> evidence -> status. Status: ok / partial / missing."""
    known = [r for r in referenced if r.get("catalogue_id")]
    cited = {_compact_is(_base_is(r["catalogue_id"])) for r in known}
    pool = list(suggestions)
    for rel in _related_bulk([r["catalogue_id"] for r in known], per=40).values():
        pool += [x for x in rel if x["relation"] == "Normative reference" and _compact_is(_base_is(x["is_number"])) not in cited]
    rows = []
    for key, label, types, pattern, query in COVERAGE_ROWS:
        clause = _tender_clause(text, pattern)
        std = next((r for r in known if r.get("type") in types), None) if types else None
        evidence, status, note = None, "missing", ""
        if std:
            qid = _qdrant_sid(std["catalogue_id"])
            if qid and query:
                try:
                    hits = _qdrant_hits_to_dict(_hybrid_search(query, 1, standard_id=qid).points)
                    if hits:
                        ev = _evidence(hits[0])
                        evidence = {"section": ev["section"], "pages": ev["pages"]}
                except Exception:
                    pass
            status = "ok"
            note = "Covered by a cited standard" + ("" if evidence else " (catalogue only; no clause evidence)")
            if not evidence and not std.get("indexed"):
                status = "ok"
        elif clause:
            vague = _VAGUE.search(clause)
            status = "partial" if vague or types else "ok"
            note = (f"Vague wording (“{vague.group(0)}”) — not enforceable" if vague else
                    ("Mentioned in tender but no standard cited" if types else "Stated in tender"))
        else:
            note = "Not addressed in the tender"
        if key == "certification":
            mandatory = [r["catalogue_id"] for r in known if _compliance_summary(r["catalogue_id"]).get("mandatory")]
            if mandatory and status != "ok":
                status = "missing" if not clause else "partial"
                note = f"Compulsory certification applies to {', '.join(mandatory[:3])} but the tender does not require it clearly"
            elif mandatory:
                note = f"Compulsory certification applies to {', '.join(mandatory[:3])}"
        suggestion = None
        if status != "ok" and types:
            sug = next((sgt for sgt in pool if sgt.get("type") in types), None)
            if sug:
                suggestion = {"is_number": sug["is_number"], "title": sug.get("title", "")}
        rows.append({"key": key, "requirement": label, "standard": std["catalogue_id"] if std else None,
                     "evidence": evidence, "clause": clause, "status": status, "note": note, "suggestion": suggestion})
    return rows


@app.post("/tender/analyze")
async def tender_analyze(file: UploadFile = File(...), top_k: int = 6,
                         user: Optional[dict] = Depends(current_user_optional)):
    filename = file.filename or "tender.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported.")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Uploaded file is empty.")
    size_mb = len(raw) / (1024 * 1024)
    if size_mb > settings.TENDER_MAX_MB:
        raise HTTPException(413, f"File is {size_mb:.1f} MB, over the {settings.TENDER_MAX_MB} MB limit.")

    tender_id = uuid.uuid4().hex[:12]
    stored = UPLOAD_DIR / f"{tender_id}.pdf"
    stored.write_bytes(raw)
    try:
        text, pages = await asyncio.to_thread(extract_pdf_text, stored)
    except Exception as exc:
        raise HTTPException(422, f"Could not read this PDF: {exc}")
    if len(text.strip()) < 200:
        raise HTTPException(422, "This PDF has too little extractable text (it may be a scanned image). OCR is required.")

    # 1. Referenced standards, resolved against the catalogue and the RAG index.
    referenced = []
    for item in extract_mentioned_is(text)[:60]:
        sid = _standard_lookup(item["is_number"])
        entry = dict(item)
        if not sid:
            similar = _same_number_variants(item["is_number"])
            entry |= {"status": "not_in_catalogue", "catalogue_id": None, "title": "", "type": "general",
                      "type_label": "General", "indexed": False, "similar": similar}
        else:
            info = _std_info(sid)
            editions = _editions(sid)
            entry |= {"catalogue_id": sid, "title": info.get("title", ""), "type": info["type"],
                      "type_label": info["type_label"], "indexed": info["indexed"],
                      "status": "indexed" if info["indexed"] else "catalogue_only",
                      "latest_edition": editions[0] if editions else sid,
                      "dated": _year_of(item["is_number"]) is not None}
        referenced.append(entry)

    # 2. Outdated / undated references (catalogue editions + revision dataset).
    outdated, undated = [], []
    for r in referenced:
        if r["status"] == "not_in_catalogue":
            if r.get("similar"):
                outdated.append({"referenced": r["is_number"], "current": ", ".join(r["similar"][:3]),
                                 "message": "This edition is not in the catalogue (likely withdrawn or split into parts); "
                                            f"current related standards: {', '.join(r['similar'][:3])}."})
            continue
        ref_year = _year_of(r["is_number"])
        latest = r["latest_edition"]
        if ref_year is None:
            undated.append({"is_number": r["is_number"], "latest_edition": latest,
                            "message": f"Reference has no edition year; specify the edition (latest in catalogue: {latest})."})
        elif _compact_is(r["is_number"]) != _compact_is(latest) and (_year_of(latest) or 0) > ref_year:
            outdated.append({"referenced": r["is_number"], "current": latest,
                             "message": f"{r['is_number']} has a later edition {latest}; review before publishing."})
        rev = get_revision(r["catalogue_id"])
        data = rev.get("data") or {}
        if data.get("status") and str(data["status"]).lower() in {"withdrawn", "superseded"}:
            outdated.append({"referenced": r["is_number"], "current": data.get("superseded_by") or data.get("current") or "—",
                             "message": f"Marked {data['status']} in the revision records; replaced by {data.get('superseded_by') or data.get('current') or 'a later standard'}.",
                             "demo": rev.get("demo", False)})

    # 3. LLM review of requirements / ambiguities / gaps.
    product, requirements, ambiguities, incomplete = "", [], [], []
    warning = None
    if _llm_available():
        try:
            response, _, _ = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": TENDER_ANALYZE_PROMPT},
                            {"role": "user", "content": text[:18000]}], 2200, settings.TENDER_LLM_TIMEOUT_S, True)
            parsed = _extract_json(_llm_text(response))
            product = str(parsed.get("product") or "")
            requirements = [str(x) for x in parsed.get("requirements", [])][:12]
            ambiguities = [x if isinstance(x, dict) else {"clause": "", "issue": str(x), "suggestion": ""}
                           for x in _flatten(parsed.get("ambiguities", []))][:8]
            incomplete = [x if isinstance(x, dict) else {"area": "", "issue": str(x)}
                          for x in _flatten(parsed.get("incomplete", []))][:8]
        except Exception as exc:
            warning = f"AI review unavailable: {exc}"
    else:
        warning = "LLM key not configured; requirement review skipped."
    for u in undated:
        ambiguities.append({"clause": u["is_number"], "issue": "Standard cited without edition year.",
                            "suggestion": f"Cite the edition, e.g. {u['latest_edition']}."})

    # 4. Suggested additional standards: recommendations not referenced + allied standards of referenced ones.
    referenced_compact = {_compact_is(_base_is(r["catalogue_id"] or r["is_number"])) for r in referenced}
    suggestions: list[dict] = []
    query = (product + ". " + " ".join(requirements)).strip(". ") or text[:1500]
    try:
        rec = await _recommend_core(query, "en", top_k)
        for r in rec["recommendations"]:
            if _compact_is(_base_is(r["is_number"])) not in referenced_compact:
                suggestions.append(r | {"why": "Relevant to the tender requirements but not referenced."})
    except Exception as exc:
        warning = (warning + " " if warning else "") + f"Recommendation search unavailable: {exc}"
    known_ids = [r["catalogue_id"] for r in referenced if r["catalogue_id"]]
    tender_words = set(_words(text[:20000]))
    allied_missing = []
    for src, rel in _related_bulk(known_ids, per=20).items():
        src_dept = (_std_info(src).get("dept") or "")
        for x in rel:
            x_info = _std_info(x["is_number"])
            # Graph edges can be noisy: keep allied standards from the same department or sharing vocabulary.
            relevant = (x_info.get("dept") and x_info.get("dept") == src_dept) or len(set(_words(x.get("title", ""))) & tender_words) >= 2
            if relevant and x["relation"] == "Normative reference" and _compact_is(_base_is(x["is_number"])) not in referenced_compact \
                    and not any(a["is_number"] == x["is_number"] for a in allied_missing):
                allied_missing.append(x | {"required_by": src,
                                           "why": f"Normative reference of {src}, not cited in the tender."})

    coverage = await asyncio.to_thread(_coverage_matrix, text, referenced, suggestions)

    report = {
        "coverage": coverage,
        "tender_id": tender_id, "kind": "analysis", "filename": filename, "pages": pages,
        "char_count": len(text), "pdf_path": str(stored), "product": product,
        "mentioned_standards": referenced,
        "missing_standards": suggestions[:top_k],
        "allied_missing": allied_missing[:12],
        "requirements": requirements, "ambiguities": ambiguities, "incomplete": incomplete,
        "revision_warnings": outdated, "undated_references": undated,
        "summary": {
            "total_mentioned": len(referenced),
            "indexed": sum(1 for r in referenced if r["status"] == "indexed"),
            "catalogue_only": sum(1 for r in referenced if r["status"] == "catalogue_only"),
            "not_in_catalogue": sum(1 for r in referenced if r["status"] == "not_in_catalogue"),
            "missing_count": len(suggestions[:top_k]) + len(allied_missing[:12]),
            "requirements": len(requirements), "ambiguities": len(ambiguities),
            "incomplete": len(incomplete), "revision_warnings": len(outdated),
        },
        "warning": warning,
    }
    _save_tender(report, user)
    log_activity(user, "analysis", f"Analyzed tender: {filename}", tender_id)
    return report


@app.get("/tender/{tender_id}")
def tender_get(tender_id: str):
    record = _load_tender(tender_id)
    if not record:
        raise HTTPException(404, "Tender not found.")
    return record


# -----------------------------------------------------------------------------
# Tender generation + LaTeX + PDF
# -----------------------------------------------------------------------------
_LATEX_MAP = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    "°": r"\textdegree{}", "±": r"$\pm$", "×": r"$\times$", "≤": r"$\leq$", "≥": r"$\geq$",
    "µ": r"$\mu$", "μ": r"$\mu$", "–": "--", "—": "---", "‘": "`", "’": "'", "“": "``", "”": "''",
    "₹": "Rs.", "•": r"\textbullet{}", "…": "...", " ": " ", "<": r"\textless{}", ">": r"\textgreater{}",
}


def _latex_escape(text: str) -> str:
    out = []
    for ch in str(text or ""):
        if ch in _LATEX_MAP:
            out.append(_LATEX_MAP[ch])
        elif ord(ch) < 256:
            out.append(ch)
        # characters pdflatex cannot typeset (e.g. Devanagari) are dropped
    return "".join(out)


def _latex_body(body: str) -> str:
    body = re.sub(r"<br\s*/?>", "\n", str(body or ""), flags=re.I)
    body = re.sub(r"</?[a-zA-Z][^>]*>", "", body)
    lines = [x.rstrip() for x in body.replace("\r", "").split("\n")]
    out, in_list = [], False
    for line in lines:
        s = line.strip()
        bullet = re.match(r"^(?:[-*•]|\d+[.)])\s+(.*)", s)
        if bullet:
            if not in_list:
                out.append(r"\begin{itemize}")
                in_list = True
            out.append(r"\item " + _latex_escape(re.sub(r"\*\*(.+?)\*\*", r"\1", bullet.group(1))))
            continue
        if in_list:
            out.append(r"\end{itemize}")
            in_list = False
        if s:
            out.append(_latex_escape(re.sub(r"\*\*(.+?)\*\*", r"\1", s)) + "\n")
    if in_list:
        out.append(r"\end{itemize}")
    return "\n".join(out)


def _render_latex(req: TenderGenerateReq, generated: dict, standards: list[dict], tender_id: str) -> str:
    e = _latex_escape
    rows = []
    for i, std in enumerate(standards, 1):
        rows.append(f"{i} & {e(std.get('is_number'))} & {e(std.get('title') or '—')} & {e(std.get('type_label') or '')} \\\\")
    std_table = "\n".join(rows) or r"\multicolumn{4}{l}{No standards selected.} \\"
    meta = [("Organisation", req.organization), ("Buyer / Department", req.buyer), ("Tender reference", req.reference_no or tender_id.upper()),
            ("Quantity", req.quantity), ("Delivery location", req.delivery_location), ("Delivery period", req.delivery_period),
            ("Date of issue", datetime.now().strftime("%d %B %Y"))]
    meta_rows = "\n".join(f"\\textbf{{{e(k)}}} & {e(v)} \\\\" for k, v in meta if v)
    sections = []
    for sec in generated.get("sections", []):
        sections.append(f"\\section{{{e(sec.get('heading', 'Section'))}}}\n{_latex_body(sec.get('body', ''))}")
    summary = _latex_body(generated.get("summary", ""))
    return rf"""\documentclass[11pt,a4paper]{{article}}
\usepackage[T1]{{fontenc}}
\usepackage{{lmodern}}
\usepackage{{textcomp}}
\usepackage[margin=2.2cm]{{geometry}}
\usepackage{{array}}
\usepackage{{tabularx}}
\usepackage{{longtable}}
\usepackage{{booktabs}}
\usepackage{{enumitem}}
\usepackage{{parskip}}
\usepackage{{titlesec}}
\usepackage{{hyperref}}
\hypersetup{{colorlinks=true,linkcolor=black,urlcolor=black,pdftitle={{{e(req.title)}}}}}
\setlist{{nosep,leftmargin=1.4em}}
\titleformat{{\section}}{{\large\bfseries}}{{\thesection.}}{{0.6em}}{{}}
\renewcommand{{\arraystretch}}{{1.25}}
\begin{{document}}

\begin{{center}}
{{\large\bfseries {e(req.organization)}}}\\[4pt]
{{\small Technical Specification for Procurement}}\\[14pt]
{{\LARGE\bfseries {e(req.title)}}}\\[10pt]
\end{{center}}
\noindent\rule{{\textwidth}}{{0.6pt}}

\begin{{tabularx}}{{\textwidth}}{{@{{}}>{{\raggedright\arraybackslash}}p{{4.2cm}}X@{{}}}}
{meta_rows}
\end{{tabularx}}

\noindent\rule{{\textwidth}}{{0.4pt}}

{summary}

\section*{{Applicable Indian Standards}}
The goods shall conform to the latest editions (including amendments) of the following Indian Standards,
unless otherwise stated.

\begin{{longtable}}{{@{{}}>{{\raggedright\arraybackslash}}p{{0.6cm}}>{{\raggedright\arraybackslash}}p{{4.3cm}}>{{\raggedright\arraybackslash}}p{{7.4cm}}>{{\raggedright\arraybackslash}}p{{2.7cm}}@{{}}}}
\toprule
\textbf{{No.}} & \textbf{{IS number}} & \textbf{{Title}} & \textbf{{Type}} \\
\midrule
\endhead
{std_table}
\bottomrule
\end{{longtable}}

{chr(10).join(sections)}

\vspace{{2em}}
\noindent\textit{{Drafting note: prepared with the BIS Inspector assistant from the procurement inputs and
the selected Indian Standards. The procuring authority shall verify applicability, current editions,
certification requirements and commercial terms before publication.}}

\vspace{{3em}}
\noindent\begin{{tabularx}}{{\textwidth}}{{@{{}}X r@{{}}}}
 & \rule{{5cm}}{{0.4pt}} \\
 & Authorised Signatory \\
 & {e(req.organization)} \\
\end{{tabularx}}

\end{{document}}
"""


def _fallback_tender(req: TenderGenerateReq, standards: list[dict]) -> dict:
    names = "\n".join(f"- {x['is_number']} — {x.get('title', '')}" for x in standards)
    spec = "To be specified by the procuring authority"
    return {
        "summary": f"This document sets out the technical specification for {req.title}. "
                   f"The goods shall conform to the Indian Standards listed below.",
        "sections": [
            {"heading": "Scope of Supply", "body": f"Supply of {req.title}" + (f", quantity {req.quantity}" if req.quantity else "")
             + (f", delivered to {req.delivery_location}" if req.delivery_location else "") + "."},
            {"heading": "Technical Requirements", "body": req.requirements or spec},
            {"heading": "Applicable Indian Standards", "body": "The goods shall conform to:\n" + names},
            {"heading": "Testing Requirements", "body": req.testing or "Type and acceptance tests shall be carried out as per the test methods of the applicable Indian Standards."},
            {"heading": "Inspection", "body": req.inspection or "Pre-dispatch inspection by the purchaser or its authorised agency."},
            {"heading": "Certification and Compliance", "body": req.certification or "Valid BIS certification/licence where applicable to the product."},
            {"heading": "Marking, Packing and Documentation", "body": "Marking and packing as per the applicable Indian Standards. Test reports and certificates shall accompany each lot."},
            {"heading": "Delivery and Installation", "body": req.delivery_period or spec},
            {"heading": "Acceptance Criteria", "body": "Acceptance is subject to conformity with this specification and the applicable Indian Standards."},
            {"heading": "Warranty", "body": req.warranty or spec},
        ],
    }


@app.post("/tender/generate")
async def tender_generate(req: TenderGenerateReq, user: Optional[dict] = Depends(current_user_optional)):
    if not req.selected_standards:
        raise HTTPException(400, "Select at least one Indian Standard before generating the tender.")
    sids: list[str] = []
    for value in req.selected_standards[:15]:
        sid = _standard_lookup(value) or normalize_is(value)
        if sid not in sids:
            sids.append(sid)
    meta = _standard_metadata(sids)
    standards = [{"is_number": sid, "title": (meta.get(sid) or {}).get("title", ""),
                  "type": (meta.get(sid) or {}).get("type", "general"),
                  "type_label": (meta.get(sid) or {}).get("type_label", "General"),
                  "indexed": _is_indexed(sid), "compliance": _compliance_summary(sid)} for sid in sids]

    evidence = []
    query = " ".join([req.title, req.requirements, req.testing]).strip() or "technical requirements"
    for sid in sids:
        qid = _qdrant_sid(sid)
        if not qid:
            continue
        try:
            result = await asyncio.to_thread(_hybrid_search, query, 3, qid)
            evidence.extend(_qdrant_hits_to_dict(result.points))
        except Exception as exc:
            log.warning("tender evidence retrieval failed for %s: %s", sid, exc)

    provider = model = None
    warning = None
    if _llm_available():
        prompt = ("Procurement inputs:\n" + json.dumps(req.model_dump(exclude={"draft_id"}), ensure_ascii=False, indent=2)
                  + "\n\nSelected standards (CATALOGUE ONLY = full text not indexed):\n"
                  + "\n".join(f"- {s['is_number']} | {s['title']} | {s['type_label']} | {'indexed' if s['indexed'] else 'CATALOGUE ONLY'}"
                              + (" | BIS certification record available" if s["compliance"]["available"] else "") for s in standards)
                  + "\n\nRetrieved evidence excerpts:\n" + _format_context(evidence[:16]))
        try:
            response, provider, model = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": TENDER_GENERATE_PROMPT}, {"role": "user", "content": prompt}],
                3500, settings.TENDER_LLM_TIMEOUT_S, True)
            generated = _extract_json(_llm_text(response))
            if not generated.get("sections"):
                raise ValueError("model returned no sections")
        except Exception as exc:
            log.warning("tender generation LLM failed: %s", exc)
            warning = "AI drafting unavailable; a standard template was used."
            generated = _fallback_tender(req, standards)
    else:
        generated = _fallback_tender(req, standards)

    tender_id = uuid.uuid4().hex[:12]
    latex = _render_latex(req, generated, standards, tender_id)
    tex_path = GENERATED_DIR / f"{tender_id}.tex"
    tex_path.write_text(latex, encoding="utf-8")
    record = {
        "tender_id": tender_id, "kind": "generated", "title": req.title, "organization": req.organization,
        "input": req.model_dump(), "standards": standards, "generated": generated, "latex": latex,
        "tex_path": str(tex_path), "provider": provider, "model": model, "pdf_available": False,
        "evidence": [_evidence(h) | {"standard_id": h["standard_id"]} for h in evidence[:16]], "warning": warning,
    }
    _save_tender(record, user)
    if user and req.draft_id:
        _mongo_try(lambda db: db.projects.update_one({"_id": req.draft_id, "user_id": user["_id"]},
                                                     {"$set": {"tender_id": tender_id, "status": "generated", "updated_at": _now()}}))
    log_activity(user, "tender", f"Generated tender: {req.title}", tender_id)
    return record


@app.put("/tender/{tender_id}/latex")
def tender_update_latex(tender_id: str, body: dict, user: Optional[dict] = Depends(current_user_optional)):
    record = _load_tender(tender_id)
    if not record:
        raise HTTPException(404, "Tender not found.")
    latex = str(body.get("latex") or "")
    if "\\begin{document}" not in latex:
        raise HTTPException(400, "LaTeX must contain \\begin{document}.")
    record["latex"] = latex
    record["pdf_available"] = False
    _save_tender(record, user) if user else TENDER_STORE.__setitem__(tender_id, record)
    return {"ok": True}


def _find_latex() -> tuple[Optional[str], str]:
    """Locate a LaTeX engine: PATH, common MiKTeX / TeX Live installs, or a bundled Tectonic."""
    if settings.LATEX_COMPILER and Path(settings.LATEX_COMPILER).exists():
        name = Path(settings.LATEX_COMPILER).stem.lower()
        return settings.LATEX_COMPILER, "tectonic" if "tectonic" in name else "pdflatex"
    for exe in ("pdflatex", "xelatex"):
        found = shutil.which(exe)
        if found:
            return found, "pdflatex"
    found = shutil.which("tectonic")
    if found:
        return found, "tectonic"
    candidates = [BASE_DIR / "bin" / "tectonic.exe", BASE_DIR / "bin" / "tectonic"]
    local = os.environ.get("LOCALAPPDATA", "")
    for root in [Path(local) / "Programs" / "MiKTeX", Path("C:/Program Files/MiKTeX"), Path("C:/Program Files (x86)/MiKTeX")]:
        candidates.append(root / "miktex" / "bin" / "x64" / "pdflatex.exe")
    for tl in sorted(Path("C:/texlive").glob("20*"), reverse=True) if Path("C:/texlive").exists() else []:
        candidates.append(tl / "bin" / "windows" / "pdflatex.exe")
        candidates.append(tl / "bin" / "win64" / "pdflatex.exe")
    for c in candidates:
        if c.exists():
            return str(c), "tectonic" if "tectonic" in c.name else "pdflatex"
    return None, ""


def _compile_remote(latex: str, pdf_path: Path) -> None:
    """Optional fallback (LATEX_REMOTE=true): compile on texlive.net."""
    files = {"filecontents[]": (None, latex), "filename[]": (None, "document.tex"),
             "engine": (None, "pdflatex"), "return": (None, "pdf")}
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        r = client.post("https://texlive.net/cgi-bin/latexcgi", files=files)
    if r.status_code != 200 or not r.content.startswith(b"%PDF"):
        raise RuntimeError(f"Remote LaTeX compile failed ({r.status_code}): {r.text[:600]}")
    pdf_path.write_bytes(r.content)


async def _compile_local(compiler: Optional[str], kind: str, work: Path, local_tex: Path) -> None:
    if not compiler:
        raise RuntimeError("no local LaTeX engine")
    if kind == "tectonic":
        proc = await asyncio.to_thread(
            subprocess.run, [compiler, "--outdir", str(work), str(local_tex)],
            capture_output=True, text=True, timeout=300, cwd=str(work), stdin=subprocess.DEVNULL)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or "Tectonic compilation failed")[-1500:])
        return
    for _ in range(2):  # second pass settles longtable widths
        proc = await asyncio.to_thread(
            subprocess.run,
            [compiler, "-interaction=nonstopmode", "-halt-on-error", "-output-directory", str(work), str(local_tex)],
            capture_output=True, text=True, timeout=180, cwd=str(work), stdin=subprocess.DEVNULL,
        )
        if proc.returncode != 0:
            raise RuntimeError((proc.stdout or proc.stderr or "LaTeX compilation failed")[-1500:])


@app.post("/tender/{tender_id}/compile")
async def tender_compile(tender_id: str, user: Optional[dict] = Depends(current_user_optional)):
    record = _load_tender(tender_id)
    if not record:
        raise HTTPException(404, "Tender not found.")
    compiler, kind = _find_latex()
    if not compiler and not settings.LATEX_REMOTE:
        return {"available": False, "latex": record["latex"],
                "message": "No LaTeX engine found. Install MiKTeX (pdflatex), place tectonic.exe in bis_api/bin, "
                           "or set LATEX_REMOTE=true in bis_api/.env to compile on texlive.net."}
    work = GENERATED_DIR / tender_id
    work.mkdir(exist_ok=True)
    local_tex = work / f"{tender_id}.tex"
    local_tex.write_text(record["latex"], encoding="utf-8")
    pdf_path = work / f"{tender_id}.pdf"
    try:
        try:
            await _compile_local(compiler, kind, work, local_tex)
        except Exception as local_exc:
            if not settings.LATEX_REMOTE:
                raise
            log.warning("local LaTeX failed (%s); falling back to texlive.net", str(local_exc)[:200])
            await asyncio.to_thread(_compile_remote, record["latex"], pdf_path)
        if not pdf_path.exists():
            raise RuntimeError("LaTeX compiler completed but no PDF was produced")
        record["pdf_path"] = str(pdf_path)
        record["pdf_available"] = True
        _save_tender(record, user) if user else _mongo_try(lambda db: db.tenders.update_one(
            {"_id": tender_id}, {"$set": {"pdf_path": str(pdf_path), "pdf_available": True}}))
        log_activity(user, "pdf", f"Compiled PDF: {record.get('title', tender_id)}", tender_id)
        return {"available": True, "tender_id": tender_id, "pdf_url": f"/tender/{tender_id}/pdf"}
    except subprocess.TimeoutExpired:
        return {"available": False, "message": "LaTeX compilation timed out (MiKTeX may be waiting to install a package)."}
    except Exception as exc:
        return {"available": False, "message": str(exc)}


@app.get("/tender/{tender_id}/pdf")
def tender_pdf(tender_id: str, download: bool = False):
    record = _load_tender(tender_id)
    if not record or not record.get("pdf_available"):
        raise HTTPException(404, "Compiled PDF not available.")
    path = Path(record["pdf_path"])
    if not path.exists():
        raise HTTPException(404, "Compiled PDF file not found.")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", record.get("title") or tender_id)[:60] + ".pdf"
    return FileResponse(path, media_type="application/pdf", filename=name,
                        content_disposition_type="attachment" if download else "inline")


@app.get("/tender/{tender_id}/source")
def tender_source(tender_id: str):
    record = _load_tender(tender_id)
    if not record or record.get("kind") != "analysis" or not record.get("pdf_path"):
        raise HTTPException(404, "Uploaded PDF not available.")
    return FileResponse(record["pdf_path"], media_type="application/pdf", content_disposition_type="inline")


@app.get("/llm-test")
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


@app.get("/debug/sections")
def debug_sections(q: str = "456"):
    with _memgraph.session() as s:
        a = s.run("MATCH (sec:Section) WHERE sec.standard_id CONTAINS $q RETURN DISTINCT sec.standard_id AS sid, count(*) AS n", q=q).data()
        b = s.run("MATCH (st:Standard)-[:HAS_SECTION]->(sec) WHERE st.is_number CONTAINS $q RETURN DISTINCT st.is_number AS sid, count(*) AS n", q=q).data()
        c = s.run("MATCH (st:Standard) WHERE st.is_number CONTAINS $q RETURN st.is_number AS sid LIMIT 20", q=q).data()
    return {"by_prop": a, "by_rel": b, "nodes": c}


@app.get("/debug/schema")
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

