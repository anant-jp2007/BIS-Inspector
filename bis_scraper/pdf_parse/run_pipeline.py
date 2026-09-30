"""
run_pipeline.py — self-contained (no config.py needed)

Walks: pdf_allcommitte/<dept_folder>/*.pdf  OR  pdf_allcommitte/*.pdf (flat)
Output: pdf_allcommitte.extracted/<dept_folder>/<stem>.chunks.json

Per PDF:
  1. Extract chunks JSON + tables markdown
  2. Embed into Qdrant
  3. Ingest hierarchy into Memgraph

Usage:
    python run_pipeline.py
    python run_pipeline.py --dept AYD
    python run_pipeline.py --file "pdf_allcommitte/bis_AYD.../IS_x.pdf"
    python run_pipeline.py --force
    python run_pipeline.py --skip-qdrant
    python run_pipeline.py --skip-memgraph
    python run_pipeline.py --skip-extract
    python run_pipeline.py --skip-existing-qdrant
"""

from __future__ import annotations
import argparse
import json
import re
import sys
import uuid
from collections import Counter
from pathlib import Path

# ---------------- CONFIG (inline, no external file) ----------------
QDRANT_URL     = "http://localhost:6333"
COLLECTION     = "bis_chunks"
EMBED_MODEL    = "BAAI/bge-m3"
EMBED_DIM      = 1024
MEMGRAPH_URI   = "bolt://localhost:7687"
MEMGRAPH_AUTH  = ("", "")

PDF_ROOT_DEFAULT = Path("pdf_allcommitte")
OUT_ROOT_DEFAULT = Path("pdf_allcommitte.extracted")
MD_SUBDIR        = "markdown"

# ---------------- PDF libs ----------------
try:
    import pymupdf as fitz
except ImportError:
    import fitz
import pdfplumber

# ---------------- Qdrant ----------------
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, VectorParams, PointStruct,
    Filter, FieldCondition, MatchValue,
)
from sentence_transformers import SentenceTransformer

# ---------------- Memgraph ----------------
from neo4j import GraphDatabase

# ---------------- lazy globals ----------------
_model = None
_qdrant = None
_memgraph = None

def get_model():
    global _model
    if _model is None:
        print(f"[embed] loading model: {EMBED_MODEL}")
        _model = SentenceTransformer(EMBED_MODEL)
    return _model

def get_qdrant():
    global _qdrant
    if _qdrant is None:
        _qdrant = QdrantClient(url=QDRANT_URL)
    return _qdrant

def get_memgraph():
    global _memgraph
    if _memgraph is None:
        _memgraph = GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)
    return _memgraph

# ---------------- regex / constants ----------------
HEADING_RE = re.compile(
    r'^\s*(\d+(?:\.\d+)*)\s+([A-Z][A-Za-z0-9 \-\(\)\/,\.\:\;\&\'\[\]]+?)\s*$'
)
MAX_TITLE_LEN = 200
MIN_TITLE_LEN = 3
NS = uuid.UUID("6e2d4c71-8f2a-4e11-9c9c-1234567890ab")

TABLE_SETTINGS_LIST = [
    {"vertical_strategy": "text", "horizontal_strategy": "text"},
    {"vertical_strategy": "text", "horizontal_strategy": "lines"},
    {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
    {"vertical_strategy": "lines", "horizontal_strategy": "text"},
    {"vertical_strategy": "lines", "horizontal_strategy": "lines",
     "snap_tolerance": 3, "join_tolerance": 3,
     "edge_min_length": 3, "intersection_tolerance": 3},
]

def dept_alias_from_folder(name: str) -> str:
    m = re.match(r'bis_([A-Za-z0-9]+)_', name)
    return m.group(1).upper() if m else name.upper()

# ================================================================
# STAGE 1 — PDF → chunks
# ================================================================
def _table_to_md(rows):
    if not rows: return ""
    cleaned = [[(str(c) if c is not None else "").replace("\n", " ").strip() for c in r] for r in rows]
    cleaned = [r for r in cleaned if any(r)]
    if len(cleaned) < 2: return ""
    header = cleaned[0]
    ncols = max(len(r) for r in cleaned)
    if ncols < 2: return ""
    header = (header + [""]*ncols)[:ncols]
    header = [c.replace("|", "\\|") for c in header]
    md = "| " + " | ".join(header) + " |\n"
    md += "|" + "|".join(["---"]*ncols) + "|\n"
    for r in cleaned[1:]:
        r = (r + [""]*ncols)[:ncols]
        r = [c.replace("|", "\\|") for c in r]
        md += "| " + " | ".join(r) + " |\n"
    return md.rstrip()

def extract_tables(pdf_path: Path, md_dir: Path, stem: str, out_dir: Path):
    md_dir.mkdir(parents=True, exist_ok=True)
    tables_by_page = {}
    ctr = [0]
    def reg(pno, bbox, md, n):
        ctr[0] += 1
        tid = f"t{ctr[0]:04d}"
        f = md_dir / f"{stem}_{tid}.md"
        f.write_text(md, encoding="utf-8")
        rel = f.relative_to(out_dir).as_posix()
        tables_by_page.setdefault(pno, []).append({
            "bbox": bbox, "tid": tid, "markdown_file": rel, "n_rows": n,
        })

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                picked = []
                for st in TABLE_SETTINGS_LIST:
                    try:
                        found = page.find_tables(table_settings=st)
                    except Exception:
                        continue
                    valid = []
                    for t in found:
                        try:
                            data = t.extract()
                        except Exception:
                            continue
                        rows = [r for r in (data or []) if any(c for c in r)]
                        if len(rows) >= 2:
                            valid.append((t, data, len(rows)))
                    if valid:
                        picked = valid
                        print(f"    [p{pno}] {len(valid)} table(s) "
                              f"({st.get('vertical_strategy')}/{st.get('horizontal_strategy')})")
                        break
                for t, data, n in picked:
                    md = _table_to_md(data)
                    if md:
                        reg(pno, t.bbox, md, n)
    except Exception as e:
        print(f"    pdfplumber err: {e}")

    if not tables_by_page:
        try:
            doc = fitz.open(pdf_path)
            for pno, page in enumerate(doc, start=1):
                try:
                    tabs = page.find_tables()
                except Exception:
                    continue
                for t in tabs.tables:
                    try:
                        data = t.extract()
                    except Exception:
                        continue
                    rows = [r for r in (data or []) if any(c for c in r)]
                    if len(rows) < 2: continue
                    md = _table_to_md(data)
                    if md:
                        print(f"    [p{pno}] table via pymupdf fallback")
                        reg(pno, t.bbox, md, len(rows))
            doc.close()
        except Exception as e:
            print(f"    pymupdf tables err: {e}")
    return tables_by_page

def get_body_font_size(doc):
    sizes = Counter()
    for page in doc:
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0: continue
            for line in b["lines"]:
                for sp in line["spans"]:
                    t = sp["text"].strip()
                    if len(t) > 15:
                        sizes[round(sp["size"])] += len(t)
    return sizes.most_common(1)[0][0] if sizes else 10

def extract_blocks(page):
    data = page.get_text("dict")
    blocks = []
    for b in data["blocks"]:
        if b.get("type") != 0: continue
        bbox = b["bbox"]
        parts, max_sz, bold = [], 0, False
        for line in b["lines"]:
            lp = []
            for sp in line["spans"]:
                lp.append(sp["text"])
                max_sz = max(max_sz, sp["size"])
                if "bold" in sp["font"].lower() or "black" in sp["font"].lower():
                    bold = True
            parts.append("".join(lp).strip())
        text = "\n".join(p for p in parts if p).strip()
        if not text: continue
        blocks.append({"bbox": bbox, "text": text,
                       "max_font_size": max_sz, "is_bold": bold,
                       "page": page.number})
    pw = page.rect.width
    mid = pw / 2
    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        w = x1 - x0
        if w > pw * 0.7: b["column"] = -1
        elif (x0 + x1) / 2 < mid: b["column"] = 0
        else: b["column"] = 1
    blocks.sort(key=lambda b: (0 if b["column"]==-1 else 1,
                               b["column"] if b["column"]>=0 else 0,
                               b["bbox"][1], b["bbox"][0]))
    return blocks

def heading_level(n): return n.count(".") + 1

def try_parse_heading(block, body_size):
    text = block["text"].strip()
    if not text or len(text) > MAX_TITLE_LEN: return None
    flat = " ".join(text.split())
    m = HEADING_RE.match(flat)
    if not m: return None
    number, title = m.group(1), m.group(2).strip()
    if len(title) < MIN_TITLE_LEN: return None
    if not (block["is_bold"] or block["max_font_size"] >= body_size + 0.5):
        return None
    return {"number": number, "title": title, "level": heading_level(number)}

def build_chunks(pdf_path: Path, out_dir: Path, md_dir: Path, dept: str):
    doc = fitz.open(pdf_path)
    stem = pdf_path.stem
    body_size = get_body_font_size(doc)
    tables_by_page = extract_tables(pdf_path, md_dir, stem, out_dir)

    all_blocks = []
    for page in doc:
        for b in extract_blocks(page):
            b["page"] = page.number + 1
            all_blocks.append(b)

    chunks = []
    ctr = [0]
    def new_id():
        ctr[0] += 1
        return f"c{ctr[0]:04d}"

    root = {"id": new_id(), "parent_id": None, "children_ids": [],
            "level": 0, "heading_number": None, "heading_title": None,
            "hierarchy_path": [], "chunk_type": "root",
            "text": "", "tables": [], "page_numbers": []}
    chunks.append(root)
    stack = [(None, root["id"])]
    current = root
    rels = []

    for block in all_blocks:
        h = try_parse_heading(block, body_size)
        if h:
            while len(stack) > 1 and stack[-1][0] is not None \
                    and stack[-1][0].count(".") + 1 >= h["level"]:
                stack.pop()
            pid = stack[-1][1]
            parent = next(c for c in chunks if c["id"] == pid)
            path = parent["hierarchy_path"] + [f"{h['number']} {h['title']}"]
            c = {"id": new_id(), "parent_id": pid, "children_ids": [],
                 "level": h["level"], "heading_number": h["number"],
                 "heading_title": h["title"], "hierarchy_path": path,
                 "chunk_type": "section", "text": "",
                 "tables": [], "page_numbers": [block["page"]]}
            chunks.append(c)
            parent["children_ids"].append(c["id"])
            rels.append({"from": pid, "to": c["id"], "type": "contains"})
            rels.append({"from": c["id"], "to": pid, "type": "child_of"})
            sib = parent["children_ids"]
            if len(sib) >= 2:
                rels.append({"from": sib[-2], "to": sib[-1], "type": "sibling_next"})
            stack.append((h["number"], c["id"]))
            current = c
            block["chunk_id"] = c["id"]
            continue
        if current["text"]:
            current["text"] += "\n" + block["text"]
        else:
            current["text"] = block["text"]
        if block["page"] not in current["page_numbers"]:
            current["page_numbers"].append(block["page"])
        block["chunk_id"] = current["id"]

    all_tables = {}
    for pno, tables in tables_by_page.items():
        pb = sorted([b for b in all_blocks if b["page"] == pno], key=lambda b: b["bbox"][1])
        for t in tables:
            top = t["bbox"][1]
            prec = None
            for b in pb:
                if b["bbox"][1] < top: prec = b
                else: break
            cid = prec["chunk_id"] if prec and "chunk_id" in prec else root["id"]
            all_tables[t["tid"]] = {"chunk_id": cid, "page": pno,
                                     "markdown_file": t["markdown_file"],
                                     "n_rows": t["n_rows"]}
            for c in chunks:
                if c["id"] == cid:
                    c["tables"].append(t["tid"])
                    break
            rels.append({"from": cid, "to": t["tid"], "type": "references_table"})

    def tree(cid):
        node = {"id": cid}
        for c in chunks:
            if c["id"] == cid:
                for ch in c["children_ids"]:
                    node[ch] = tree(ch)
                break
        return node
    hierarchy_tree = tree(root["id"])

    first = doc[0].get_text().strip().split("\n")
    sid, tparts = "", []
    for line in first[:8]:
        if re.match(r'^IS\s+\d+', line):
            sid = line.strip()
        elif len(line.strip()) > 10 and not sid:
            tparts.append(line.strip())

    result = {
        "standard": {"id": sid or stem,
                     "title": " ".join(tparts) if tparts else "",
                     "source_pdf": str(pdf_path),
                     "dept": dept,
                     "total_pages": len(doc),
                     "body_font_size": body_size},
        "chunks": chunks,
        "hierarchy_tree": hierarchy_tree,
        "tables": all_tables,
        "relationships": rels,
    }
    doc.close()
    return result

def stage1_extract(pdf: Path, out_dir: Path, dept: str, force: bool):
    md_dir = out_dir / MD_SUBDIR
    out_json = out_dir / f"{pdf.stem}.chunks.json"
    if out_json.exists() and not force:
        print(f"  [skip] {out_json.name}")
        return json.loads(out_json.read_text(encoding="utf-8"))
    out_dir.mkdir(parents=True, exist_ok=True)
    md_dir.mkdir(parents=True, exist_ok=True)
    data = build_chunks(pdf, out_dir, md_dir, dept)
    out_json.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    n_sec = sum(1 for c in data["chunks"] if c["chunk_type"] == "section")
    n_tab = len(data["tables"])
    print(f"  [extract] → {out_json.name} ({n_sec} sec, {n_tab} tab)")
    return data

# ================================================================
# STAGE 2 — Qdrant
# ================================================================
def _pid(u): return str(uuid.uuid5(NS, u))

def ensure_collection():
    c = get_qdrant()
    names = [x.name for x in c.get_collections().collections]
    if COLLECTION not in names:
        c.create_collection(COLLECTION,
            vectors_config=VectorParams(size=EMBED_DIM, distance=Distance.COSINE))
        print(f"[qdrant] created '{COLLECTION}'")
    else:
        print(f"[qdrant] using '{COLLECTION}'")

def std_in_qdrant(sid: str) -> bool:
    hits, _ = get_qdrant().scroll(COLLECTION, limit=1,
        scroll_filter=Filter(must=[FieldCondition(key="standard_id",
                                                   match=MatchValue(value=sid))]))
    return bool(hits)

def _build_points(data, chunks_json: Path):
    model = get_model()
    sid   = data["standard"]["id"]
    stitle = data["standard"].get("title", "")
    src   = data["standard"].get("source_pdf", "")
    dept  = data["standard"].get("dept", "")
    pages = data["standard"].get("total_pages", 0)
    pts = []

    for c in data.get("chunks", []):
        if c.get("chunk_type") != "section": continue
        body = (c.get("text") or "").strip()
        hn = c.get("heading_number") or ""
        ht = c.get("heading_title") or ""
        text = (f"{hn} {ht}".strip() + "\n" + body).strip()
        if not text: continue
        uid = f"{sid}::{c['id']}"
        vec = model.encode(text, normalize_embeddings=True).tolist()
        pts.append(PointStruct(id=_pid(uid), vector=vec, payload={
            "uid": uid, "kind": "section",
            "standard_id": sid, "standard_title": stitle,
            "source_pdf": src, "dept": dept, "total_pages": pages,
            "chunk_id": c["id"], "parent_id": c.get("parent_id"),
            "level": c.get("level"),
            "heading_number": hn, "heading_title": ht,
            "hierarchy_path": c.get("hierarchy_path", []),
            "text": text, "tables": c.get("tables", []),
            "page_numbers": c.get("page_numbers", []),
        }))

    for tid, ti in (data.get("tables") or {}).items():
        rel = ti.get("markdown_file")
        if not rel: continue
        mdp = chunks_json.parent / rel
        if not mdp.exists(): continue
        md = mdp.read_text(encoding="utf-8")
        parent = next((x for x in data["chunks"] if x["id"] == ti.get("chunk_id")), None)
        heading = ""
        ppath = []
        if parent:
            heading = f"{parent.get('heading_number')} {parent.get('heading_title')}".strip()
            ppath = parent.get("hierarchy_path", [])
        text = f"Table {tid} | {heading}\n{md}".strip()
        uid = f"{sid}::{tid}"
        vec = model.encode(text, normalize_embeddings=True).tolist()
        pts.append(PointStruct(id=_pid(uid), vector=vec, payload={
            "uid": uid, "kind": "table",
            "standard_id": sid, "standard_title": stitle,
            "source_pdf": src, "dept": dept, "total_pages": pages,
            "table_id": tid, "parent_chunk_id": ti.get("chunk_id"),
            "page": ti.get("page"), "heading": heading,
            "markdown": md, "hierarchy_path": ppath,
        }))
    return pts

def stage2_embed(data, chunks_json: Path, skip_existing: bool):
    sid = data["standard"]["id"]
    if skip_existing and std_in_qdrant(sid):
        print(f"  [skip-qdrant] {sid}")
        return
    pts = _build_points(data, chunks_json)
    if not pts:
        print(f"  [qdrant] {sid}: 0 points")
        return
    c = get_qdrant()
    for i in range(0, len(pts), 64):
        c.upsert(COLLECTION, points=pts[i:i+64])
    print(f"  [qdrant] {sid}: {len(pts)} points")

# ================================================================
# STAGE 3 — Memgraph
# ================================================================
def _mg_std(tx, sid, title, src, pages, dept):
    tx.run("""MERGE (s:Standard {is_number:$sid})
              SET s.source_pdf = coalesce(s.source_pdf, $src),
                  s.total_pages = coalesce(s.total_pages, $pages),
                  s.dept = coalesce(s.dept, $dept)""",
           sid=sid, src=src, pages=pages, dept=dept)

def _mg_sections(tx, sid, chunks):
    for c in chunks:
        if c.get("chunk_type") != "section": continue
        uid = f"{sid}::{c['id']}"
        tx.run("""MERGE (sec:Section {uid:$uid})
                  SET sec.standard_id=$sid, sec.chunk_id=$cid, sec.level=$lvl,
                      sec.heading_number=$hn, sec.heading_title=$ht,
                      sec.text=$txt, sec.hierarchy_path=$hp, sec.page_numbers=$pgs""",
               uid=uid, sid=sid, cid=c["id"], lvl=c.get("level"),
               hn=c.get("heading_number"), ht=c.get("heading_title"),
               txt=(c.get("text") or ""), hp=c.get("hierarchy_path") or [],
               pgs=[int(p) for p in (c.get("page_numbers") or [])])

def _mg_edges(tx, sid, chunks):
    by_id = {c["id"]: c for c in chunks if c.get("chunk_type") == "section"}
    for c in by_id.values():
        uid = f"{sid}::{c['id']}"
        parent = by_id.get(c.get("parent_id"))
        if parent is None:
            tx.run("""MATCH (s:Standard {is_number:$sid}), (sec:Section {uid:$uid})
                      MERGE (s)-[:HAS_SECTION]->(sec)""", sid=sid, uid=uid)
        else:
            puid = f"{sid}::{parent['id']}"
            tx.run("""MATCH (p:Section {uid:$puid}), (ch:Section {uid:$cuid})
                      MERGE (p)-[:HAS_CHILD]->(ch)""", puid=puid, cuid=uid)
    for p in by_id.values():
        sibs = p.get("children_ids", [])
        for i in range(1, len(sibs)):
            tx.run("""MATCH (a:Section {uid:$a}), (b:Section {uid:$b})
                      MERGE (a)-[:NEXT_SIBLING]->(b)""",
                   a=f"{sid}::{sibs[i-1]}", b=f"{sid}::{sibs[i]}")

def _mg_tables(tx, sid, tables):
    for tid, info in (tables or {}).items():
        uid = f"{sid}::{tid}"
        tx.run("""MERGE (t:Table {uid:$uid})
                  SET t.standard_id=$sid, t.table_id=$tid, t.page=$page,
                      t.markdown_file=$md, t.n_rows=$rows""",
               uid=uid, sid=sid, tid=tid, page=info.get("page"),
               md=info.get("markdown_file"), rows=info.get("n_rows"))
        pcid = info.get("chunk_id")
        if not pcid: continue
        tx.run("""MATCH (sec:Section {uid:$puid}), (t:Table {uid:$tuid})
                  MERGE (sec)-[:REFERENCES_TABLE]->(t)""",
               puid=f"{sid}::{pcid}", tuid=uid)

def stage3_memgraph(data):
    sid = data["standard"]["id"]
    dept = data["standard"].get("dept", "")
    d = get_memgraph()
    with d.session() as s:
        s.execute_write(_mg_std, sid,
                        data["standard"].get("title", ""),
                        data["standard"].get("source_pdf", ""),
                        data["standard"].get("total_pages", 0), dept)
        s.execute_write(_mg_sections, sid, data["chunks"])
        s.execute_write(_mg_edges, sid, data["chunks"])
        s.execute_write(_mg_tables, sid, data.get("tables") or {})
    print(f"  [memgraph] {sid}: {len(data['chunks'])} chunks")

# ================================================================
# ORCHESTRATOR
# ================================================================
def run_one(pdf: Path, dept_folder: str, out_root: Path, args):
    dept = dept_alias_from_folder(dept_folder)
    out_dir = out_root / dept_folder
    print(f"\n=== [{dept}] {pdf.name} ===")

    if not args.skip_extract:
        try:
            data = stage1_extract(pdf, out_dir, dept, args.force)
        except Exception as e:
            import traceback; traceback.print_exc()
            return
    else:
        j = out_dir / f"{pdf.stem}.chunks.json"
        if not j.exists():
            print(f"  [FAIL] missing {j}")
            return
        data = json.loads(j.read_text(encoding="utf-8"))

    cj = out_dir / f"{pdf.stem}.chunks.json"

    if not args.skip_qdrant:
        try:
            stage2_embed(data, cj, skip_existing=args.skip_existing_qdrant)
        except Exception as e:
            import traceback; traceback.print_exc()

    if not args.skip_memgraph:
        try:
            stage3_memgraph(data)
        except Exception as e:
            import traceback; traceback.print_exc()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=None, help="Process one PDF")
    ap.add_argument("--dept", default=None, help="Only this dept alias (AYD, CED...)")
    ap.add_argument("--pdf-root", default=str(PDF_ROOT_DEFAULT))
    ap.add_argument("--out-root", default=str(OUT_ROOT_DEFAULT))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--skip-extract", action="store_true")
    ap.add_argument("--skip-qdrant", action="store_true")
    ap.add_argument("--skip-memgraph", action="store_true")
    ap.add_argument("--skip-existing-qdrant", action="store_true")
    args = ap.parse_args()

    pdf_root = Path(args.pdf_root)
    out_root = Path(args.out_root)

    if not pdf_root.exists():
        print(f"[FAIL] missing root folder: {pdf_root}")
        print(f"       Create it or pass --pdf-root <path>")
        sys.exit(1)

    print(f"PDF root : {pdf_root.resolve()}")
    print(f"Out root : {out_root.resolve()}\n")

    jobs = []
    if args.file:
        p = Path(args.file)
        if not p.exists():
            print(f"[FAIL] file not found: {p}"); sys.exit(1)
        jobs.append((p, p.parent.name))
    else:
        # handle both: pdf_allcommitte/*.pdf  AND  pdf_allcommitte/<dept>/*.pdf
        top_pdfs = sorted(pdf_root.glob("*.pdf"))
        if top_pdfs:
            print(f"[flat] {len(top_pdfs)} PDF(s) directly in {pdf_root.name}/")
            for p in top_pdfs:
                jobs.append((p, pdf_root.name))
        for sub in sorted(pdf_root.iterdir()):
            if not sub.is_dir(): continue
            if args.dept and dept_alias_from_folder(sub.name) != args.dept.upper():
                continue
            ps = sorted(sub.glob("*.pdf"))
            if ps:
                print(f"[dept] {sub.name}: {len(ps)} PDF(s)")
                for p in ps:
                    jobs.append((p, sub.name))

    if not jobs:
        print("[FAIL] no PDFs found"); sys.exit(1)

    print(f"\nTotal: {len(jobs)} PDF(s)\n")

    if not args.skip_qdrant:
        ensure_collection()

    for pdf, dept_folder in jobs:
        run_one(pdf, dept_folder, out_root, args)

    if _memgraph is not None:
        _memgraph.close()
    print("\nAll done.")

if __name__ == "__main__":
    main()