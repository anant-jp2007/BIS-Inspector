"""
Tender Backend — BGE-M3 + Memgraph + full tender generation.
"""

import os
import re
from contextlib import asynccontextmanager
from typing import Optional
from functools import lru_cache

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from pydantic_settings import BaseSettings

from qdrant_client import QdrantClient, models
from neo4j import GraphDatabase
from FlagEmbedding import BGEM3FlagModel
from openai import OpenAI

load_dotenv()


# ─────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────
class Settings(BaseSettings):
    qdrant_host: str = os.getenv("QDRANT_HOST", "localhost")
    qdrant_port: int = int(os.getenv("QDRANT_PORT", 6333))
    qdrant_collection: str = os.getenv("QDRANT_COLLECTION", "bis_chunks")
    memgraph_host: str = os.getenv("MEMGRAPH_HOST", "localhost")
    memgraph_port: int = int(os.getenv("MEMGRAPH_PORT", 7687))
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "meta-llama/llama-3.3-70b-instruct:free")

    top_k_dense: int = 20
    top_k_sparse: int = 20
    top_k_final: int = 8

settings = Settings()


# ─────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────
CONTENT_FIELDS = ("text", "content", "markdown", "body")

def get_searchable_text(payload: dict) -> str:
    for key in CONTENT_FIELDS:
        val = payload.get(key)
        if val:
            return val
    return ""


# ─────────────────────────────────────────────────────────────
# MODELS
# ─────────────────────────────────────────────────────────────
class ProductInput(BaseModel):
    product_name: str
    product_description: Optional[str] = None
    quantity: Optional[str] = None
    dept: Optional[str] = None

class TenderRequest(BaseModel):
    products: list[ProductInput]
    include_debug: bool = True

class ChunkResult(BaseModel):
    chunk_id: str
    text: str
    metadata: dict
    score: float

class ProductResult(BaseModel):
    product_name: str
    query_used: str
    tender_clause: str
    retrieved_chunks: list[ChunkResult] = []

class TenderResponse(BaseModel):
    results: list[ProductResult]

class FullTenderRequest(BaseModel):
    products: list[ProductInput]
    include_debug: bool = True

class FullTenderResult(BaseModel):
    product_name: str
    dept: Optional[str] = None
    primary_standards: list[str] = []
    referred_standards: list[str] = []
    tender_document: str
    retrieved_chunks: list[ChunkResult] = []
    referred_chunks: list[ChunkResult] = []

class FullTenderResponse(BaseModel):
    results: list[FullTenderResult]


# ─────────────────────────────────────────────────────────────
# CLIENTS
# ─────────────────────────────────────────────────────────────
@lru_cache
def get_qdrant() -> QdrantClient:
    return QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)

@lru_cache
def get_memgraph():
    return GraphDatabase.driver(
        f"bolt://{settings.memgraph_host}:{settings.memgraph_port}"
    )

@lru_cache
def get_m3():
    return BGEM3FlagModel("BAAI/bge-m3", use_fp16=True)

@lru_cache
def get_llm():
    return OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=settings.openrouter_api_key,
    )


# ─────────────────────────────────────────────────────────────
# EMBEDDINGS
# ─────────────────────────────────────────────────────────────
def embed_dense(text: str) -> list[float]:
    out = get_m3().encode([text], return_dense=True, return_sparse=False,
                          return_colbert_vecs=False)
    return out["dense_vecs"][0].tolist()

def embed_sparse(text: str):
    out = get_m3().encode([text], return_dense=False, return_sparse=True,
                          return_colbert_vecs=False)
    weights = out["lexical_weights"][0]
    return [int(k) for k in weights.keys()], [float(v) for v in weights.values()]


# ─────────────────────────────────────────────────────────────
# MEMGRAPH EXPANSION
# ─────────────────────────────────────────────────────────────
def expand_from_graph(product_name: str) -> list[str]:
    driver = get_memgraph()
    terms: list[str] = []
    try:
        with driver.session() as session:
            result = session.run(
                """
                MATCH (p)-[r]->(n)
                WHERE toLower(coalesce(p.name,'')) CONTAINS toLower($name)
                   OR toLower(coalesce(p.title,'')) CONTAINS toLower($name)
                RETURN DISTINCT coalesce(n.name, n.title, n.standard_id) AS name
                LIMIT 10
                """,
                name=product_name,
            )
            for rec in result:
                if rec["name"]:
                    terms.append(rec["name"])
    except Exception as e:
        print(f"[memgraph] expansion skipped: {e}")
    return terms


# ─────────────────────────────────────────────────────────────
# HYBRID SEARCH
# ─────────────────────────────────────────────────────────────
def hybrid_search(query_text: str, dept: Optional[str] = None,
                  top_k: Optional[int] = None) -> list[dict]:
    client = get_qdrant()
    top_k = top_k or settings.top_k_final

    dense_vec = embed_dense(query_text)
    sparse_idx, sparse_val = embed_sparse(query_text)

    query_filter = None
    if dept:
        query_filter = models.Filter(must=[models.FieldCondition(
            key="dept", match=models.MatchValue(value=dept))])

    try:
        res = client.query_points(
            collection_name=settings.qdrant_collection,
            prefetch=[
                models.Prefetch(query=dense_vec, using="dense",
                                limit=settings.top_k_dense),
                models.Prefetch(
                    query=models.SparseVector(indices=sparse_idx, values=sparse_val),
                    using="sparse",
                    limit=settings.top_k_sparse,
                ),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            query_filter=query_filter,
            limit=top_k,
            with_payload=True,
        )
        return [{
            "chunk_id": str(p.id),
            "text": get_searchable_text(p.payload),
            "metadata": p.payload,
            "score": float(p.score),
        } for p in res.points]
    except Exception as e:
        print(f"[qdrant] hybrid search failed: {e}")
        return []


# ─────────────────────────────────────────────────────────────
# RETRIEVAL PIPELINE
# ─────────────────────────────────────────────────────────────
def retrieve_for_product(product: ProductInput) -> tuple[str, list[dict]]:
    base_query = f"{product.product_name} {product.product_description or ''}".strip()
    chunks = hybrid_search(base_query, dept=product.dept)

    for term in expand_from_graph(product.product_name)[:3]:
        chunks.extend(hybrid_search(term, dept=product.dept, top_k=3))

    seen, unique = set(), []
    for c in chunks:
        if c["chunk_id"] not in seen:
            unique.append(c)
            seen.add(c["chunk_id"])
    return base_query, unique[:settings.top_k_final]


# ─────────────────────────────────────────────────────────────
# STANDARD EXTRACTION + REFERRED FETCH
# ─────────────────────────────────────────────────────────────
STANDARD_PATTERN = re.compile(
    r"\bIS\s+\d{2,5}(?:\s*:\s*\d{4})?(?:\s*\(\s*Part\s*\d+\s*\))?",
    re.IGNORECASE,
)

def _base_is(s: str) -> str:
    """'IS 1489 (Part 1):2015' -> 'IS 1489' for dedup."""
    m = re.match(r"IS\s*(\d+)", s.upper())
    return f"IS {m.group(1)}" if m else s.upper().strip()

def extract_standards_from_chunks(chunks: list[dict]) -> list[str]:
    found = set()
    for c in chunks:
        sid = c["metadata"].get("standard_id")
        if sid:
            found.add(sid.strip())
        for match in STANDARD_PATTERN.findall(c["text"] or ""):
            found.add(re.sub(r"\s+", " ", match).strip())
    return sorted(found)

def fetch_by_standard_ids(standard_ids: list[str], dept: Optional[str] = None,
                          per_std: int = 3) -> list[dict]:
    """
    Full-text match on standard_id — 'IS 269' matches 'IS 269 : 2015'.
    Requires a TEXT payload index on 'standard_id'.
    Falls back to MatchValue if MatchText fails.
    """
    client = get_qdrant()
    out: list[dict] = []
    seen_ids: set[str] = set()

    for sid in standard_ids[:10]:
        pts = []
        # Try MatchText first (partial match, e.g. "IS 269" -> "IS 269 : 2015")
        try:
            must = [models.FieldCondition(key="standard_id",
                                          match=models.MatchText(text=sid))]
            if dept:
                must.append(models.FieldCondition(
                    key="dept", match=models.MatchValue(value=dept)))
            pts, _ = client.scroll(
                collection_name=settings.qdrant_collection,
                scroll_filter=models.Filter(must=must),
                limit=per_std,
                with_payload=True,
            )
        except Exception as e:
            print(f"[fetch MatchText {sid}] {e}")

        # Fallback: exact MatchValue
        if not pts:
            try:
                must = [models.FieldCondition(key="standard_id",
                                              match=models.MatchValue(value=sid))]
                if dept:
                    must.append(models.FieldCondition(
                        key="dept", match=models.MatchValue(value=dept)))
                pts, _ = client.scroll(
                    collection_name=settings.qdrant_collection,
                    scroll_filter=models.Filter(must=must),
                    limit=per_std,
                    with_payload=True,
                )
            except Exception as e:
                print(f"[fetch MatchValue {sid}] {e}")

        for p in pts:
            pid = str(p.id)
            if pid in seen_ids:
                continue
            seen_ids.add(pid)
            out.append({
                "chunk_id": pid,
                "text": get_searchable_text(p.payload),
                "metadata": p.payload,
                "score": 0.0,
            })
    return out


# ─────────────────────────────────────────────────────────────
# LLM: TENDER CLAUSE + FULL DOCUMENT
# ─────────────────────────────────────────────────────────────
def build_context(chunks: list[dict]) -> str:
    parts = []
    for c in chunks:
        m = c["metadata"]
        header_lines = [
            f"Standard: {m.get('standard_id', 'N/A')}",
            f"Page: {m.get('page', '?')}",
        ]
        if m.get("heading") or m.get("heading_title"):
            header_lines.append(f"Heading: {m.get('heading') or m.get('heading_title')}")
        if m.get("hierarchy_path"):
            header_lines.append(f"Path: {' > '.join(m['hierarchy_path'])}")
        parts.append("\n".join(header_lines) + "\n---\n" + (c["text"][:1500] if c["text"] else ""))
    return "\n\n".join(parts)


def generate_tender_clause(product_name: str, chunks: list[dict]) -> str:
    if not chunks:
        return f"[No matching standards found for '{product_name}'.]"
    context = build_context(chunks)
    prompt = f"""You are a tender preparation assistant.

Product: {product_name}

Relevant standards and clauses:
{context}

Task: Write a concise, professional tender clause / technical specification for this product.
Cite applicable standard IDs (e.g. IS 18192 : 2023) explicitly.
Return plain text."""
    try:
        resp = get_llm().chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        return resp.choices[0].message.content or ""
    except Exception as e:
        return f"[LLM error: {e}]"


def generate_full_tender(product: ProductInput,
                         primary_chunks: list[dict],
                         referred_chunks: list[dict]) -> str:
    primary_ctx = build_context(primary_chunks) if primary_chunks else "(none)"
    referred_ctx = build_context(referred_chunks) if referred_chunks else "(none fetched)"

    prompt = f"""You are a government tender preparation assistant.
Produce a complete, structured tender document for the product below.

PRODUCT
Name: {product.product_name}
Description: {product.product_description or "N/A"}
Quantity: {product.quantity or "N/A"}
Department: {product.dept or "N/A"}

PRIMARY STANDARDS:
{primary_ctx}

REFERRED STANDARDS:
{referred_ctx}

Write sections:
1. SCOPE
2. APPLICABLE STANDARDS (list every primary + referred IS number)
3. TECHNICAL SPECIFICATION / CLAUSES
4. QUALITY ASSURANCE (sampling, testing, BIS certification)
5. MARKING AND PACKAGING
6. REFERRED STANDARDS (each referred IS + one-line purpose)

Rules:
- Only cite standards present in the context above.
- Preserve exact IS numbers.
- If a section has no data, write "Not specified in provided standards."
- Plain text. No markdown #, no code fences."""
    try:
        resp = get_llm().chat.completions.create(
            model=settings.llm_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2200,
        )
        return resp.choices[0].message.content or ""
    except Exception as e:
        return f"[LLM error: {e}]"


# ─────────────────────────────────────────────────────────────
# FASTAPI
# ─────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    client = get_qdrant()
    try:
        if client.collection_exists(settings.qdrant_collection):
            info = client.get_collection(settings.qdrant_collection)
            print(f"[startup] '{settings.qdrant_collection}' ready. count={info.points_count}")
            # Ensure text index on standard_id exists (needed for referred fetch)
            try:
                client.create_payload_index(
                    collection_name=settings.qdrant_collection,
                    field_name="standard_id",
                    field_schema=models.TextIndexParams(
                        type="text", tokenizer="word",
                        lowercase=True, min_token_len=1, max_token_len=20,
                    ),
                )
                print("[startup] text index ensured on 'standard_id'")
            except Exception as e:
                print(f"[startup] text index note: {e}")
        else:
            print(f"[startup] WARNING: collection '{settings.qdrant_collection}' not found")
    except Exception as e:
        print(f"[startup] Qdrant check failed: {e}")
    yield

app = FastAPI(title="Tender Backend", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/search-only")
def search_only(req: TenderRequest):
    out = []
    for product in req.products:
        query_used, chunks = retrieve_for_product(product)
        out.append({"product": product.product_name, "query": query_used, "chunks": chunks})
    return {"results": out}


@app.post("/tender", response_model=TenderResponse)
def generate_tender(req: TenderRequest):
    results = []
    for product in req.products:
        try:
            query_used, chunks = retrieve_for_product(product)
            tender_text = generate_tender_clause(product.product_name, chunks)
            results.append(ProductResult(
                product_name=product.product_name,
                query_used=query_used,
                tender_clause=tender_text,
                retrieved_chunks=chunks if req.include_debug else [],
            ))
        except Exception as e:
            raise HTTPException(500, f"Failed for '{product.product_name}': {e}")
    return TenderResponse(results=results)


@app.post("/tender/full", response_model=FullTenderResponse)
def tender_full(req: FullTenderRequest):
    results: list[FullTenderResult] = []
    for product in req.products:
        query_used, primary_chunks = retrieve_for_product(product)

        all_standards = extract_standards_from_chunks(primary_chunks)

        primary_std_set = {
            c["metadata"].get("standard_id")
            for c in primary_chunks
            if c["metadata"].get("standard_id")
        }
        primary_bases = {_base_is(s) for s in primary_std_set}
        referred_std = [s for s in all_standards if _base_is(s) not in primary_bases]

        referred_chunks = fetch_by_standard_ids(
            referred_std, dept=product.dept, per_std=2
        )

        tender_doc = generate_full_tender(product, primary_chunks, referred_chunks)

        results.append(FullTenderResult(
            product_name=product.product_name,
            dept=product.dept,
            primary_standards=sorted(primary_std_set),
            referred_standards=referred_std,
            tender_document=tender_doc,
            retrieved_chunks=primary_chunks if req.include_debug else [],
            referred_chunks=referred_chunks if req.include_debug else [],
        ))
    return FullTenderResponse(results=results)