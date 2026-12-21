"""
PDF → hierarchical JSON chunker for BIS standard documents.

Usage:
    python extract_chunks.py
    python extract_chunks.py --file "pdfs/IS_17924_2022.pdf"
    python extract_chunks.py --pdf-dir my_pdfs --out-dir my_output

Install:
    uv pip install pymupdf pdfplumber
"""

try:
    import pymupdf as fitz
except ImportError:
    import fitz

import pdfplumber
import json
import re
import argparse
from pathlib import Path
from collections import Counter


DEFAULT_PDF_DIR = "pdfs"
DEFAULT_OUT_DIR = "scraperPDF2"


HEADING_RE = re.compile(
    r'^\s*(\d+(?:\.\d+)*)\s+([A-Z][A-Za-z0-9 \-\(\)\/,\.\:\;\&\'\[\]]+?)\s*$'
)
MAX_TITLE_LEN = 200
MIN_TITLE_LEN = 3


# ---------------------------------------------------------------- table utils
# Try these in order. Text-based first because BIS tables often have
# horizontal rules but no vertical lines between columns.
TABLE_SETTINGS_LIST = [
    {"vertical_strategy": "text", "horizontal_strategy": "text"},
    {"vertical_strategy": "text", "horizontal_strategy": "lines"},
    {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
    {"vertical_strategy": "lines", "horizontal_strategy": "text"},
    {
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
        "snap_tolerance": 3,
        "join_tolerance": 3,
        "edge_min_length": 3,
        "intersection_tolerance": 3,
    },
]


def _table_to_markdown(rows):
    """Convert pdfplumber/pymupdf rows to a markdown table."""
    if not rows:
        return ""
    cleaned = []
    for r in rows:
        cleaned.append([(str(c) if c is not None else "").replace("\n", " ").strip() for c in r])
    cleaned = [r for r in cleaned if any(r)]
    if len(cleaned) < 2:
        return ""
    header = cleaned[0]
    ncols = max(len(r) for r in cleaned)
    if ncols < 2:
        return ""
    header = (header + [""] * ncols)[:ncols]
    header = [c.replace("|", "\\|") for c in header]
    md = "| " + " | ".join(header) + " |\n"
    md += "|" + "|".join(["---"] * ncols) + "|\n"
    for r in cleaned[1:]:
        r = (r + [""] * ncols)[:ncols]
        r = [c.replace("|", "\\|") for c in r]
        md += "| " + " | ".join(r) + " |\n"
    return md.rstrip()


def extract_tables(pdf_path):
    """Try multiple strategies. Fall back to pymupdf's table finder."""
    tables_by_page = {}

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                tables_found = []
                for settings in TABLE_SETTINGS_LIST:
                    try:
                        found = page.find_tables(table_settings=settings)
                    except Exception:
                        continue
                    valid = []
                    for t in found:
                        try:
                            data = t.extract()
                        except Exception:
                            continue
                        if data and len([r for r in data if any(c for c in r)]) >= 2:
                            valid.append((t, data))
                    if valid:
                        tables_found = valid
                        vs = settings.get("vertical_strategy")
                        hs = settings.get("horizontal_strategy")
                        print(f"    [page {pno}] {len(valid)} table(s) via {vs}/{hs}")
                        break
                for t, data in tables_found:
                    md = _table_to_markdown(data)
                    if not md:
                        continue
                    tables_by_page.setdefault(pno, []).append({
                        "bbox": t.bbox,
                        "markdown": md,
                        "n_rows": len([r for r in data if any(c for c in r)]),
                    })
    except Exception as e:
        print(f"    pdfplumber error: {e}")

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
                    if data and len([r for r in data if any(c for c in r)]) >= 2:
                        md = _table_to_markdown(data)
                        if md:
                            print(f"    [page {pno}] table via pymupdf fallback")
                            tables_by_page.setdefault(pno, []).append({
                                "bbox": t.bbox,
                                "markdown": md,
                                "n_rows": len([r for r in data if any(c for c in r)]),
                            })
            doc.close()
        except Exception as e:
            print(f"    pymupdf tables error: {e}")

    return tables_by_page


# ---------------------------------------------------------------- text utils
def get_body_font_size(doc):
    sizes = Counter()
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            if block.get("type") != 0:
                continue
            for line in block["lines"]:
                for span in line["spans"]:
                    txt = span["text"].strip()
                    if len(txt) > 15:
                        sizes[round(span["size"])] += len(txt)
    if not sizes:
        return 10
    return sizes.most_common(1)[0][0]


def extract_blocks(page):
    data = page.get_text("dict")
    blocks = []
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        bbox = block["bbox"]
        text_parts = []
        max_size = 0
        is_bold = False
        for line in block["lines"]:
            line_text_parts = []
            for span in line["spans"]:
                line_text_parts.append(span["text"])
                max_size = max(max_size, span["size"])
                fname = span["font"].lower()
                if "bold" in fname or "black" in fname:
                    is_bold = True
            text_parts.append("".join(line_text_parts).strip())
        text = "\n".join(t for t in text_parts if t).strip()
        if not text:
            continue
        blocks.append({
            "bbox": bbox,
            "text": text,
            "max_font_size": max_size,
            "is_bold": is_bold,
            "page": page.number,
        })

    pw = page.rect.width
    mid = pw / 2
    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        width = x1 - x0
        if width > pw * 0.7:
            b["column"] = -1
        elif (x0 + x1) / 2 < mid:
            b["column"] = 0
        else:
            b["column"] = 1

    blocks.sort(key=lambda b: (
        0 if b["column"] == -1 else 1,
        b["column"] if b["column"] >= 0 else 0,
        b["bbox"][1],
        b["bbox"][0],
    ))
    return blocks


def heading_level(number):
    return number.count(".") + 1


def try_parse_heading(block, body_size):
    text = block["text"].strip()
    if not text or len(text) > MAX_TITLE_LEN:
        return None
    flat = " ".join(text.split())
    m = HEADING_RE.match(flat)
    if not m:
        return None
    number, title = m.group(1), m.group(2).strip()
    if len(title) < MIN_TITLE_LEN:
        return None
    prominent = block["is_bold"] or block["max_font_size"] >= body_size + 0.5
    if not prominent:
        return None
    return {"number": number, "title": title, "level": heading_level(number)}


# ---------------------------------------------------------------- main
def build_chunks(pdf_path, debug=False):
    doc = fitz.open(pdf_path)
    body_size = get_body_font_size(doc)
    tables_by_page = extract_tables(pdf_path)

    all_blocks = []
    for page in doc:
        for b in extract_blocks(page):
            b["page"] = page.number + 1
            all_blocks.append(b)

    chunks = []
    chunk_counter = [0]

    def new_chunk_id():
        chunk_counter[0] += 1
        return f"c{chunk_counter[0]:04d}"

    root = {
        "id": new_chunk_id(),
        "parent_id": None,
        "children_ids": [],
        "level": 0,
        "heading_number": None,
        "heading_title": None,
        "hierarchy_path": [],
        "chunk_type": "root",
        "text": "",
        "tables": [],
        "page_numbers": [],
    }
    chunks.append(root)

    stack = [(None, root["id"])]
    current = root
    relationships = []

    for block in all_blocks:
        heading = try_parse_heading(block, body_size)

        if heading:
            while len(stack) > 1 and stack[-1][0] is not None \
                    and stack[-1][0].count(".") + 1 >= heading["level"]:
                stack.pop()

            parent_id = stack[-1][1]
            parent_chunk = next(c for c in chunks if c["id"] == parent_id)
            path = parent_chunk["hierarchy_path"] + [f"{heading['number']} {heading['title']}"]

            chunk = {
                "id": new_chunk_id(),
                "parent_id": parent_id,
                "children_ids": [],
                "level": heading["level"],
                "heading_number": heading["number"],
                "heading_title": heading["title"],
                "hierarchy_path": path,
                "chunk_type": "section",
                "text": "",
                "tables": [],
                "page_numbers": [block["page"]],
            }
            chunks.append(chunk)
            parent_chunk["children_ids"].append(chunk["id"])
            relationships.append({"from": parent_id, "to": chunk["id"], "type": "contains"})
            relationships.append({"from": chunk["id"], "to": parent_id, "type": "child_of"})

            siblings = parent_chunk["children_ids"]
            if len(siblings) >= 2:
                relationships.append({
                    "from": siblings[-2], "to": siblings[-1], "type": "sibling_next"
                })

            stack.append((heading["number"], chunk["id"]))
            current = chunk
            block["chunk_id"] = chunk["id"]
            continue

        if current["text"]:
            current["text"] += "\n" + block["text"]
        else:
            current["text"] = block["text"]
        if block["page"] not in current["page_numbers"]:
            current["page_numbers"].append(block["page"])
        block["chunk_id"] = current["id"]

    # ---- Attach tables to the nearest preceding block on the same page ----
    table_counter = [0]
    all_tables = {}

    for page_no, tables in tables_by_page.items():
        page_blocks = sorted(
            [b for b in all_blocks if b["page"] == page_no],
            key=lambda b: b["bbox"][1],
        )
        for t in tables:
            table_top = t["bbox"][1]
            preceding = None
            for b in page_blocks:
                if b["bbox"][1] < table_top:
                    preceding = b
                else:
                    break
            chunk_id = preceding["chunk_id"] if preceding and "chunk_id" in preceding else root["id"]

            table_counter[0] += 1
            tid = f"t{table_counter[0]:04d}"
            all_tables[tid] = {
                "chunk_id": chunk_id,
                "page": page_no,
                "markdown": t["markdown"],
                "n_rows": t.get("n_rows", 0),
            }
            for c in chunks:
                if c["id"] == chunk_id:
                    c["tables"].append(tid)
                    break
            relationships.append({"from": chunk_id, "to": tid, "type": "references_table"})

    # ---- hierarchy_tree ----
    def build_tree(chunk_id):
        node = {"id": chunk_id}
        for c in chunks:
            if c["id"] == chunk_id:
                for child in c["children_ids"]:
                    node[child] = build_tree(child)
                break
        return node

    hierarchy_tree = build_tree(root["id"])

    # ---- Metadata ----
    first_page_text = doc[0].get_text().strip().split("\n")
    standard_id = ""
    title_parts = []
    for line in first_page_text[:8]:
        if re.match(r'^IS\s+\d+', line):
            standard_id = line.strip()
        elif len(line.strip()) > 10 and not standard_id:
            title_parts.append(line.strip())

    result = {
        "standard": {
            "id": standard_id or Path(pdf_path).stem,
            "title": " ".join(title_parts) if title_parts else "",
            "source_pdf": str(pdf_path),
            "total_pages": len(doc),
            "body_font_size": body_size,
        },
        "chunks": chunks,
        "hierarchy_tree": hierarchy_tree,
        "tables": all_tables,
        "relationships": relationships,
    }
    doc.close()
    return result


# ---------------------------------------------------------------- driver
def process_one_pdf(pdf_path: Path, out_dir: Path):
    try:
        print(f"  → {pdf_path.name}")
        result = build_chunks(pdf_path)

        out_file = out_dir / f"{pdf_path.stem}.chunks.json"
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        n_sections = sum(1 for c in result["chunks"] if c["chunk_type"] == "section")
        n_tables = len(result["tables"])
        print(f"      ✓ {n_sections} sections, {n_tables} tables → {out_file.name}")
        return True, {"sections": n_sections, "tables": n_tables}

    except Exception as e:
        import traceback
        print(f"      ✗ FAILED: {e}")
        traceback.print_exc()
        return False, {"error": str(e)}


def process_folder(pdf_dir: Path, out_dir: Path):
    if not pdf_dir.exists():
        print(f"PDF folder not found: {pdf_dir}")
        print(f"Create it with: mkdir {pdf_dir}")
        return

    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        print(f"No PDF files found in: {pdf_dir}")
        return

    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Found {len(pdfs)} PDF(s) in '{pdf_dir}/'")
    print(f"Saving outputs to '{out_dir}/'\n")

    ok, failed = 0, 0
    for i, pdf_path in enumerate(pdfs, start=1):
        print(f"[{i}/{len(pdfs)}] {pdf_path.name}")
        success, _ = process_one_pdf(pdf_path, out_dir)
        if success:
            ok += 1
        else:
            failed += 1

    print(f"\n{'='*60}")
    print(f"Done. {ok} succeeded, {failed} failed.")
    print(f"Outputs in: {out_dir.resolve()}")
    print(f"{'='*60}")


# ---------------------------------------------------------------- cli
if __name__ == "__main__":
    ap = argparse.ArgumentParser(
        description="Chunk BIS standard PDFs into hierarchical JSON."
    )
    ap.add_argument("--file", default=None, help="Process a single PDF file")
    ap.add_argument("--pdf-dir", default=DEFAULT_PDF_DIR, help=f"PDF folder (default: {DEFAULT_PDF_DIR})")
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR, help=f"Output folder (default: {DEFAULT_OUT_DIR})")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)

    if args.file:
        pdf_path = Path(args.file)
        if not pdf_path.exists():
            print(f"File not found: {pdf_path}")
            raise SystemExit(1)
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"Processing single file: {pdf_path}")
        success, _ = process_one_pdf(pdf_path, out_dir)
        raise SystemExit(0 if success else 1)
    else:
        process_folder(Path(args.pdf_dir), out_dir)