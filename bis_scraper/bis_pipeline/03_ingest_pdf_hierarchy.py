"""
03_ingest_pdf_hierarchy.py

Reads scraperPDF2/*.chunks.json and writes the section tree into Memgraph:

  (Standard) -[:HAS_SECTION]->  (Section)
  (Section)  -[:HAS_CHILD]->    (Section)
  (Section)  -[:NEXT_SIBLING]-> (Section)
  (Section)  -[:REFERENCES_TABLE]-> (Table)

Idempotent — every write uses MERGE.

Usage:
    python 03_ingest_pdf_hierarchy.py
    python 03_ingest_pdf_hierarchy.py --file scraperPDF2/IS_17924_2022.chunks.json
"""

import json
import argparse
import sys
from pathlib import Path
from neo4j import GraphDatabase
from config import MEMGRAPH_URI, MEMGRAPH_AUTH, CHUNKS_DIR


def write_standard(tx, std_id, title, src_pdf, pages):
    tx.run("""
        MERGE (s:Standard {is_number:$sid})
        SET s.source_pdf = coalesce(s.source_pdf, $src),
            s.total_pages = coalesce(s.total_pages, $pages)
    """, sid=std_id, src=src_pdf, pages=pages)


def write_sections(tx, std_id, chunks):
    for c in chunks:
        if c.get("chunk_type") != "section":
            continue
        uid = f"{std_id}::{c['id']}"
        tx.run("""
            MERGE (sec:Section {uid:$uid})
            SET sec.standard_id = $sid,
                sec.chunk_id = $cid,
                sec.level = $lvl,
                sec.heading_number = $hn,
                sec.heading_title = $ht,
                sec.text = $txt,
                sec.hierarchy_path = $hp,
                sec.page_numbers = $pgs
        """, uid=uid, sid=std_id, cid=c["id"], lvl=c.get("level"),
             hn=c.get("heading_number"), ht=c.get("heading_title"),
             txt=(c.get("text") or ""), hp=c.get("hierarchy_path") or [],
             pgs=[int(p) for p in (c.get("page_numbers") or [])])


def write_edges(tx, std_id, chunks):
    by_id = {c["id"]: c for c in chunks if c.get("chunk_type") == "section"}

    for c in by_id.values():
        uid = f"{std_id}::{c['id']}"
        parent_id = c.get("parent_id")
        parent = by_id.get(parent_id)

        # link to parent section OR to the standard if parent missing
        if parent is None:
            tx.run("""
                MATCH (s:Standard {is_number:$sid}), (sec:Section {uid:$uid})
                MERGE (s)-[:HAS_SECTION]->(sec)
            """, sid=std_id, uid=uid)
        else:
            puid = f"{std_id}::{parent['id']}"
            tx.run("""
                MATCH (p:Section {uid:$puid}), (c:Section {uid:$cuid})
                MERGE (p)-[:HAS_CHILD]->(c)
            """, puid=puid, cuid=uid)

    # sibling edges — derived from parent's children_ids order
    for parent_c in by_id.values():
        puid = f"{std_id}::{parent_c['id']}"
        siblings = parent_c.get("children_ids", [])
        for i in range(1, len(siblings)):
            a = f"{std_id}::{siblings[i-1]}"
            b = f"{std_id}::{siblings[i]}"
            tx.run("""
                MATCH (a:Section {uid:$a}), (b:Section {uid:$b})
                MERGE (a)-[:NEXT_SIBLING]->(b)
            """, a=a, b=b)


def write_tables(tx, std_id, tables):
    for tid, info in (tables or {}).items():
        uid = f"{std_id}::{tid}"
        tx.run("""
            MERGE (t:Table {uid:$uid})
            SET t.standard_id = $sid,
                t.table_id = $tid,
                t.page = $page,
                t.markdown_file = $md,
                t.n_rows = $rows
        """, uid=uid, sid=std_id, tid=tid,
             page=info.get("page"), md=info.get("markdown_file"),
             rows=info.get("n_rows"))

        parent_cid = info.get("chunk_id")
        if not parent_cid:
            continue
        puid = f"{std_id}::{parent_cid}"
        tx.run("""
            MATCH (sec:Section {uid:$puid}), (t:Table {uid:$tuid})
            MERGE (sec)-[:REFERENCES_TABLE]->(t)
        """, puid=puid, tuid=uid)


def ingest(driver, path: Path):
    data = json.load(open(path, encoding="utf-8"))
    std_id = data["standard"]["id"]

    with driver.session() as s:
        s.execute_write(write_standard, std_id,
                        data["standard"].get("title", ""),
                        data["standard"].get("source_pdf", ""),
                        data["standard"].get("total_pages", 0))
        s.execute_write(write_sections, std_id, data["chunks"])
        s.execute_write(write_edges, std_id, data["chunks"])
        s.execute_write(write_tables, std_id, data.get("tables") or {})

    print(f"[{std_id}] hierarchy ingested ({len(data['chunks'])} chunks)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default=None)
    args = ap.parse_args()

    driver = GraphDatabase.driver(MEMGRAPH_URI, auth=MEMGRAPH_AUTH)
    files = [Path(args.file)] if args.file else sorted(CHUNKS_DIR.glob("*.chunks.json"))
    if not files:
        print(f"No chunks found in {CHUNKS_DIR}/"); sys.exit(1)

    for f in files:
        try:
            ingest(driver, f)
        except Exception as e:
            print(f"[FAIL] {f}: {e}")

    driver.close()
    print("Done.")


if __name__ == "__main__":
    main()