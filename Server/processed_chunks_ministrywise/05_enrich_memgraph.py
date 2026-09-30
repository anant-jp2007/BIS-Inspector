"""
05_enrich_memgraph.py

Enriches EXISTING Standard nodes in Memgraph with the PDF section trees
extracted from each .chunks.json file:

    (Standard)  -[:HAS_SECTION]->       (Section)
    (Section)   -[:HAS_CHILD]->         (Section)
    (Section)   -[:NEXT_SIBLING]->      (Section)
    (Section)   -[:REFERENCES_TABLE]->  (Table)

Idempotent: safe to re-run. Uses MERGE everywhere.

Usage (from the folder that holds the dept subfolders):
    python 05_enrich_memgraph.py --root . --dept AYD
    python 05_enrich_memgraph.py --root . --dept CED
    python 05_enrich_memgraph.py --root .                    # all depts
    python 05_enrich_memgraph.py --file path/to/file.chunks.json
    python 05_enrich_memgraph.py --root . --dept AYD --skip-existing
"""

from __future__ import annotations
import argparse
import json
import re
import sys
import time
from pathlib import Path

from neo4j import GraphDatabase


# ------------------------------------------------------------------ config
MEMGRAPH_URI  = "bolt://localhost:7687"
MEMGRAPH_AUTH = ("", "")
DEFAULT_ROOT  = Path(".")


# ------------------------------------------------------------------ helpers
def normalize(s: str) -> str:
    """Collapse extra spaces so 'IS 17424 (Part 2) : 2020' == 'IS 17424 (Part 2):2020'."""
    if not s:
        return ""
    s = s.replace("\u00a0", " ")              # nbsp
    s = re.sub(r"\s*:\s*", ":", s)            # colon spacing
    s = re.sub(r"\s*\(\s*", " (", s)          # ' (' spacing
    s = re.sub(r"\s*\)\s*", ") ", s)          # ') ' spacing
    s = re.sub(r"\s+", " ", s).strip()
    return s


def find_existing_standard(tx, raw_id: str):
    """
    Try exact match first, then normalized match.
    Returns the is_number of the matched node or None.
    """
    # 1. exact
    rec = tx.run(
        "MATCH (s:Standard {is_number:$sid}) RETURN s.is_number AS id LIMIT 1",
        sid=raw_id,
    ).single()
    if rec:
        return rec["id"]

    # 2. normalized
    norm = normalize(raw_id)
    rec = tx.run("""
        MATCH (s:Standard)
        WHERE replace(replace(replace(s.is_number, ' :', ':'), ' (', '('), ') ', ')') = $norm
        RETURN s.is_number AS id LIMIT 1
    """, norm=re.sub(r"\s+", "", norm)).single()
    if rec:
        return rec["id"]

    return None


# ------------------------------------------------------------------ writers
def write_standard_meta(tx, std_id, title, src_pdf, dept):
    tx.run("""
        MATCH (s:Standard {is_number:$sid})
        SET s.pdf_title        = coalesce(s.pdf_title, $title),
            s.source_pdf       = coalesce(s.source_pdf, $src),
            s.pdf_dept         = coalesce(s.pdf_dept, $dept),
            s.pdf_ingested_at  = timestamp()
    """, sid=std_id, title=title or "", src=src_pdf or "", dept=dept or "")


def write_sections(tx, sid, chunks):
    for c in chunks:
        if c.get("chunk_type") != "section":
            continue
        uid = f"{sid}::{c['id']}"
        tx.run("""
            MERGE (sec:Section {uid: $uid})
            SET sec.standard_id    = $sid,
                sec.chunk_id       = $cid,
                sec.level          = $lvl,
                sec.heading_number = $hn,
                sec.heading_title  = $ht,
                sec.text           = $txt,
                sec.hierarchy_path = $hp,
                sec.page_numbers   = $pgs
        """,
            uid=uid, sid=sid, cid=c["id"], lvl=c.get("level"),
            hn=c.get("heading_number") or "",
            ht=c.get("heading_title") or "",
            txt=(c.get("text") or ""),
            hp=c.get("hierarchy_path") or [],
            pgs=[int(p) for p in (c.get("page_numbers") or [])])


def write_edges(tx, sid, chunks):
    by_id = {c["id"]: c for c in chunks if c.get("chunk_type") == "section"}

    # parent → child edges
    for c in by_id.values():
        uid = f"{sid}::{c['id']}"
        parent = by_id.get(c.get("parent_id"))
        if parent is None:
            tx.run("""
                MATCH (s:Standard {is_number:$sid}), (sec:Section {uid:$uid})
                MERGE (s)-[:HAS_SECTION]->(sec)
            """, sid=sid, uid=uid)
        else:
            puid = f"{sid}::{parent['id']}"
            tx.run("""
                MATCH (p:Section {uid:$puid}), (ch:Section {uid:$cuid})
                MERGE (p)-[:HAS_CHILD]->(ch)
            """, puid=puid, cuid=uid)

    # sibling order
    for parent_c in by_id.values():
        sibs = parent_c.get("children_ids", [])
        for i in range(1, len(sibs)):
            tx.run("""
                MATCH (a:Section {uid:$a}), (b:Section {uid:$b})
                MERGE (a)-[:NEXT_SIBLING]->(b)
            """, a=f"{sid}::{sibs[i-1]}", b=f"{sid}::{sibs[i]}")


def write_tables(tx, sid, tables):
    for tid, info in (tables or {}).items():
        uid = f"{sid}::{tid}"
        tx.run("""
            MERGE (t:Table {uid: $uid})
            SET t.standard_id   = $sid,
                t.table_id      = $tid,
                t.page          = $page,
                t.markdown_file = $md,
                t.n_rows        = $rows
        """,
            uid=uid, sid=sid, tid=tid,
            page=info.get("page"),
            md=info.get("markdown_file"),
            rows=info.get("n_rows"))

        parent_cid = info.get("chunk_id")
        if not parent_cid:
            continue
        tx.run("""
            MATCH (sec:Section {uid:$puid}), (t:Table {uid:$tuid})
            MERGE (sec)-[:REFERENCES_TABLE]->(t)
        """, puid=f"{sid}::{parent_cid}", tuid=uid)


# ------------------------------------------------------------------ ingest
def ingest(driver, chunks_json: Path, skip_existing: bool) -> str:
    data  = json.loads(chunks_json.read_text(encoding="utf-8"))
    raw_id = data["standard"]["id"]
    title  = data["standard"].get("title", "") or ""
    src    = data["standard"].get("source_pdf", "") or ""
    dept   = data["standard"].get("dept", "") or chunks_json.parent.name

    with driver.session() as s:

        # 1) find the matching Standard node in the existing graph
        matched_id = s.execute_read(find_existing_standard, raw_id)

        if matched_id is None:
            return f"NO_MATCH  ({raw_id})"

        # 2) skip if already enriched?
        if skip_existing:
            rec = s.run("""
                MATCH (s:Standard {is_number:$sid})-[:HAS_SECTION]->(:Section)
                RETURN count(*) AS n
            """, sid=matched_id).single()
            if rec and rec["n"] > 0:
                return f"SKIP  ({matched_id})"

        # 3) write everything
        s.execute_write(write_standard_meta, matched_id, title, src, dept)
        s.execute_write(write_sections, matched_id, data.get("chunks", []))
        s.execute_write(write_edges,    matched_id, data.get("chunks", []))
        s.execute_write(write_tables,   matched_id, data.get("tables") or {})

    n_sec = sum(1 for c in data.get("chunks", []) if c.get("chunk_type") == "section")
    n_tab = len(data.get("tables") or {})
    return f"OK  ({matched_id})  {n_sec} sections, {n_tab} tables"


# ------------------------------------------------------------------ driver
def discover_files(root: Path, dept: str | None) -> list[Path]:
    files = []
    if dept:
        # match folders like 'AYD', 'bis_AYD_*', etc.
        for sub in sorted(root.iterdir()):
            if sub.is_dir() and dept.upper() in sub.name.upper():
                files.extend(sorted(sub.glob("*.chunks.json")))
    else:
        for sub in sorted(root.iterdir()):
            if sub.is_dir():
                files.extend(sorted(sub.glob("*.chunks.json")))
        # also top-level files
        files.extend(sorted(root.glob("*.chunks.json")))
    return files


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT),
                    help="Folder that contains the dept subfolders (default: .)")
    ap.add_argument("--dept", default=None,
                    help="Only this department (e.g. AYD, CED)")
    ap.add_argument("--file", default=None,
                    help="Process a single .chunks.json file")
    ap.add_argument("--skip-existing", action="store_true",
                    help="Skip standards that already have sections")
    args = ap.parse_args()

    driver = GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)

    try:
        if args.file:
            files = [Path(args.file)]
        else:
            files = discover_files(Path(args.root), args.dept)

        if not files:
            print(f"No .chunks.json files found under {args.root}"
                  + (f" (dept={args.dept})" if args.dept else ""))
            sys.exit(1)

        print(f"Found {len(files)} file(s)\n")
        t0 = time.time()
        ok, skipped, no_match, failed = 0, 0, 0, 0

        for i, f in enumerate(files, 1):
            print(f"[{i}/{len(files)}] {f.name}")
            try:
                result = ingest(driver, f, skip_existing=args.skip_existing)
                print(f"  -> {result}")
                if result.startswith("OK"):
                    ok += 1
                elif result.startswith("SKIP"):
                    skipped += 1
                else:
                    no_match += 1
            except Exception as e:
                print(f"  [FAIL] {e}")
                failed += 1

        print(f"\n{'='*60}")
        print(f"Done in {time.time()-t0:.1f}s")
        print(f"  ok={ok}  skipped={skipped}  no_match={no_match}  failed={failed}")
        print(f"{'='*60}")

    finally:
        driver.close()


if __name__ == "__main__":
    main()