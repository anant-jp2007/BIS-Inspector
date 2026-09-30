"""
02_embed_chunks.py

Reads scraperPDF2/*.chunks.json, embeds every section + every table,
upserts into Qdrant collection "bis_chunks" with full metadata
(including parent section info for hierarchical retrieval).

Idempotent: point IDs are UUIDv5 derived from (standard_id, chunk_id),
so re-running overwrites the same point.

Usage:
    python 02_embed_chunks.py
    python 02_embed_chunks.py --file scraperPDF2/IS_17924_2022.chunks.json
    python 02_embed_chunks.py --skip-existing
"""

import json
import glob
import argparse
import uuid
import sys
from pathlib import Path

from sentence_transformers import SentenceTransformer
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct,
    Filter, FieldCondition, MatchValue,
)

from config import (
    QDRANT_URL, COLLECTION, EMBED_MODEL, EMBED_DIM, CHUNKS_DIR,
)

NS = uuid.UUID("6e2d4c71-8f2a-4e11-9c9c-1234567890ab")   # fixed namespace
model = SentenceTransformer(EMBED_MODEL)
client = QdrantClient(url=QDRANT_URL)


# ---------------------------------------------------------------- helpers
def ensure_collection():
    existing = [c.name for c in client.get_collections().collections]
    if COLLECTION not in existing:
        client.create_collection(
            collection_name=COLLECTION,
            vectors_config=VectorParams(size=EMBED_DIM, distance=Distance.COSINE),
        )
        print(f"[qdrant] created collection '{COLLECTION}'")
    else:
        print(f"[qdrant] using existing collection '{COLLECTION}'")


def pid(uid: str) -> str:
    return str(uuid.uuid5(NS, uid))


def standard_already_indexed(std_id: str) -> bool:
    hits, _ = client.scroll(
        collection_name=COLLECTION,
        limit=1,
        scroll_filter=Filter(
            must=[FieldCondition(key="standard_id", match=MatchValue(value=std_id))]
        ),
    )
    return len(hits) > 0


# ---------------------------------------------------------------- build points
def build_points(file_path: Path):
    with open(file_path, encoding="utf-8") as f:
        data = json.load(f)

    std_id     = data["standard"]["id"]
    std_title  = data["standard"].get("title", "")
    src_pdf    = data["standard"].get("source_pdf", "")
    total_pgs  = data["standard"].get("total_pages", 0)

    points = []

    # ---------- sections ----------
    for c in data.get("chunks", []):
        if c.get("chunk_type") != "section":
            continue

        body    = (c.get("text") or "").strip()
        hn      = c.get("heading_number") or ""
        ht      = c.get("heading_title") or ""
        heading = f"{hn} {ht}".strip()
        text    = (heading + "\n" + body).strip()

        if not text:
            continue

        uid = f"{std_id}::{c['id']}"
        vec = model.encode(text, normalize_embeddings=True).tolist()

        points.append(PointStruct(
            id=pid(uid),
            vector=vec,
            payload={
                "uid": uid,
                "kind": "section",
                "standard_id": std_id,
                "standard_title": std_title,
                "source_pdf": src_pdf,
                "total_pages": total_pgs,

                "chunk_id": c["id"],
                "parent_id": c.get("parent_id"),
                "level": c.get("level"),
                "heading_number": hn,
                "heading_title": ht,
                "hierarchy_path": c.get("hierarchy_path", []),
                "text": text,
                "tables": c.get("tables", []),
                "page_numbers": c.get("page_numbers", []),
            },
        ))

    # ---------- tables ----------
    for tid, tinfo in (data.get("tables") or {}).items():
        md_rel = tinfo.get("markdown_file")
        if not md_rel:
            continue

        md_path = file_path.parent / md_rel
        if not md_path.exists():
            print(f"  [warn] missing markdown file: {md_path}")
            continue

        md = md_path.read_text(encoding="utf-8")

        parent_chunk = next(
            (x for x in data["chunks"] if x["id"] == tinfo.get("chunk_id")),
            None,
        )
        heading = ""
        parent_path = []
        if parent_chunk:
            heading = f"{parent_chunk.get('heading_number')} {parent_chunk.get('heading_title')}".strip()
            parent_path = parent_chunk.get("hierarchy_path", [])

        text = f"Table {tid} | {heading}\n{md}".strip()
        uid = f"{std_id}::{tid}"
        vec = model.encode(text, normalize_embeddings=True).tolist()

        points.append(PointStruct(
            id=pid(uid),
            vector=vec,
            payload={
                "uid": uid,
                "kind": "table",
                "standard_id": std_id,
                "standard_title": std_title,
                "source_pdf": src_pdf,
                "total_pages": total_pgs,

                "table_id": tid,
                "parent_chunk_id": tinfo.get("chunk_id"),
                "page": tinfo.get("page"),
                "heading": heading,
                "markdown": md,
                "hierarchy_path": parent_path,
            },
        ))

    return points


def upsert_batched(points, batch=64):
    for i in range(0, len(points), batch):
        client.upsert(collection_name=COLLECTION, points=points[i:i + batch])


# ---------------------------------------------------------------- driver
def process_file(f: Path, skip_existing=False):
    try:
        data = json.load(open(f, encoding="utf-8"))
        std_id = data["standard"]["id"]

        if skip_existing and standard_already_indexed(std_id):
            print(f"[skip] {std_id} already indexed")
            return

        pts = build_points(f)
        if not pts:
            print(f"[{std_id}] no points to insert")
            return

        upsert_batched(pts)
        print(f"[{std_id}] upserted {len(pts)} points")

    except Exception as e:
        print(f"[FAIL] {f}: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=None,
                    help="Process only this chunks JSON")
    ap.add_argument("--skip-existing", action="store_true",
                    help="Skip standards already present in Qdrant")
    args = ap.parse_args()

    ensure_collection()

    if args.file:
        files = [Path(args.file)]
    else:
        files = sorted(CHUNKS_DIR.glob("*.chunks.json"))

    if not files:
        print(f"No chunk files found in {CHUNKS_DIR}/")
        sys.exit(1)

    print(f"Processing {len(files)} file(s)...\n")
    for f in files:
        process_file(f, skip_existing=args.skip_existing)

    print("\nDone.")


if __name__ == "__main__":
    main()