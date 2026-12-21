"""
PDF → hierarchical JSON chunker for BIS standard documents.

Each detected table is written to its own markdown file inside
<out_dir>/markdown/, and the JSON only stores the file path.

Usage:
    python extract_tables.py
    python extract_tables.py --file "pdfs/IS_17924_2022.pdf"
    python extract_tables.py --pdf-dir my_pdfs --out-dir my_output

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
DEFAULT_OUT_DIR = "scraperPDF3"
DEFAULT_MD_SUBDIR = "markdown"     # created inside out_dir


HEADING_RE = re.compile(
    r'^\s*(\d+(?:\.\d+)*)\s+([A-Z][A-Za-z0-9 \-\(\)\/,\.\:\;\&\'\[\]]+?)\s*$'
)
MAX_TITLE_LEN = 200
MIN_TITLE_LEN = 3


# ---------------------------------------------------------------- table utils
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

# Rows / cells that look like flowing narrative text (not table content).
# BIS clause text is dense with these connector / procedural words; real
# table cells (numbers, roman numerals, short substance names) rarely are.
STOPWORDS = {
    "the", "and", "of", "to", "at", "in", "is", "are", "for", "that",
    "with", "from", "by", "as", "on", "be", "this", "using", "an", "or",
    "it", "each", "then", "when", "into", "may", "not", "such", "shall",
    "recorded", "prescribed", "maintaining", "raising", "rate", "min",
    "chosen", "temperature", "column", "necessary", "possible", "second",
}

# Matches a table caption anywhere in a row, e.g. "Table 2 Relative Retention..."
CAPTION_RE = re.compile(r'\bTable\s+(\d+)\b', re.IGNORECASE)
# Matches a standalone "(Clause 8.2.3)" style line.
CLAUSE_RE = re.compile(r'^\(?\s*Clause\s+[\d.]+\s*\)?$', re.IGNORECASE)


def _row_is_prose(row, min_words=5, stop_ratio=0.28, min_avg_word_len=3.2):
    """
    Heuristic: a row extracted by a table-detection strategy that actually
    reads like a sentence (lots of stopwords, longish average word length,
    enough words to be a real clause) is body-text noise, not a table row.
    """
    joined = " ".join(c for c in row if c).strip()
    words = re.findall(r"[A-Za-z']+", joined.lower())
    if len(words) < min_words:
        return False
    stop_count = sum(1 for w in words if w in STOPWORDS)
    ratio = stop_count / len(words)
    avg_len = sum(len(w) for w in words) / len(words)
    return ratio >= stop_ratio and avg_len >= min_avg_word_len


def _split_into_subtables(rows):
    """
    A single pdfplumber "table" extracted with a text-based strategy can
    actually contain: paragraph noise + one or more distinct real tables
    (each introduced by a "Table N ..." caption and a "(Clause x.y.z)"
    line). This recovers the individual real tables:
      1. Drop rows that look like flowing prose.
      2. Split the remainder into groups every time a new "Table N" caption
         is seen (the caption row itself and any "(Clause ...)" row are
         dropped, since they aren't data rows).
    Returns a list of row-groups, each a candidate standalone table.
    """
    kept = [r for r in rows if not _row_is_prose(r)]
    if not kept:
        return []

    groups = []
    current = []
    for row in kept:
        joined = " ".join(c for c in row if c).strip()
        if CAPTION_RE.search(joined) and len(joined) < 120:
            if current:
                groups.append(current)
            current = []
            continue  # caption row itself isn't data
        if CLAUSE_RE.match(joined):
            continue  # "(Clause 8.2.3)" line isn't data
        current.append(row)
    if current:
        groups.append(current)

    if not groups:
        groups = [kept]

    return [g for g in groups if len(g) >= 2]


def _table_to_markdown(rows):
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


def _bbox_overlaps(a, b, thresh=0.6):
    """Rough IoU-ish overlap check to avoid registering the same physical
    table twice when it's picked up by more than one region/strategy."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return False
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = (ax1 - ax0) * (ay1 - ay0)
    area_b = (bx1 - bx0) * (by1 - by0)
    if area_a <= 0 or area_b <= 0:
        return False
    return inter / min(area_a, area_b) >= thresh


def extract_tables(pdf_path, md_dir: Path, pdf_stem: str, out_dir: Path):
    """
    Detect tables and write each one to its own markdown file under md_dir.
    Returns {page_no: [ {bbox, tid, markdown_file, n_rows}, ... ]}.

    markdown_file is a relative path from out_dir (e.g. "markdown/xyz_t0001.md").

    Table search is done per column region (full page, left half, right
    half) rather than the whole page at once, so a text-based strategy
    can't merge a paragraph in one column with a table in the other.
    Extracted rows are then cleaned: prose-like rows are dropped, and a
    single detected "table" is split back into the several real tables
    (each introduced by its own "Table N ..." caption) it may actually
    contain.
    """
    md_dir.mkdir(parents=True, exist_ok=True)
    tables_by_page = {}
    counter = [0]
    seen_bboxes_by_page = {}

    def already_seen(page_no, bbox):
        for prev in seen_bboxes_by_page.get(page_no, []):
            if _bbox_overlaps(prev, bbox):
                return True
        return False

    def register(page_no, bbox, md_content, n_rows):
        counter[0] += 1
        tid = f"t{counter[0]:04d}"
        fname = f"{pdf_stem}_{tid}.md"
        fpath = md_dir / fname
        with open(fpath, "w", encoding="utf-8") as f:
            f.write(md_content)
        rel = fpath.relative_to(out_dir).as_posix()
        tables_by_page.setdefault(page_no, []).append({
            "bbox": bbox,
            "tid": tid,
            "markdown_file": rel,
            "n_rows": n_rows,
        })
        seen_bboxes_by_page.setdefault(page_no, []).append(bbox)

    def process_candidate(page_no, bbox, data):
        """Clean + split raw extracted rows, then register each real
        sub-table that survives."""
        if not data:
            return 0
        if already_seen(page_no, bbox):
            return 0
        subtables = _split_into_subtables(data)
        registered = 0
        for sub in subtables:
            md = _table_to_markdown(sub)
            if not md:
                continue
            register(page_no, bbox, md, len(sub))
            registered += 1
        return registered

    # ---- pdfplumber: search full page, then left/right column crops ----
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                pw, ph = page.width, page.height
                mid = pw / 2
                regions = {
                    "full": page,
                    "left": page.crop((0, 0, mid, ph)),
                    "right": page.crop((mid, 0, pw, ph)),
                }

                found_any = False
                for region_name, region_page in regions.items():
                    for settings in TABLE_SETTINGS_LIST:
                        try:
                            found = region_page.find_tables(table_settings=settings)
                        except Exception:
                            continue
                        valid = []
                        for t in found:
                            try:
                                data = t.extract()
                            except Exception:
                                continue
                            n_rows = len([r for r in data if any(c for c in r)]) if data else 0
                            if data and n_rows >= 2:
                                valid.append((t, data, n_rows))
                        if not valid:
                            continue

                        vs = settings.get("vertical_strategy")
                        hs = settings.get("horizontal_strategy")
                        n_registered = 0
                        for t, data, n_rows in valid:
                            n_registered += process_candidate(pno, t.bbox, data)
                        if n_registered:
                            print(f"    [page {pno}/{region_name}] {n_registered} table(s) via {vs}/{hs}")
                            found_any = True
                        break  # first working strategy for this region wins
                # (deliberately no early break across regions: a page can
                # have a full-width table AND per-column tables/paragraphs)
    except Exception as e:
        print(f"    pdfplumber error: {e}")

    # ---- Fallback: pymupdf table finder (only if pdfplumber found nothing) ----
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
                    if not data:
                        continue
                    n_rows = len([r for r in data if any(c for c in r)])
                    if n_rows < 2:
                        continue
                    n_registered = process_candidate(pno, tuple(t.bbox), data)
                    if n_registered:
                        print(f"    [page {pno}] {n_registered} table(s) via pymupdf fallback")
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
def build_chunks(pdf_path, out_dir: Path, md_dir: Path):
    pdf_path = Path(pdf_path)
    pdf_stem = pdf_path.stem

    doc = fitz.open(pdf_path)
    body_size = get_body_font_size(doc)
    tables_by_page = extract_tables(pdf_path, md_dir, pdf_stem, out_dir)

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

            tid = t["tid"]
            all_tables[tid] = {
                "chunk_id": chunk_id,
                "page": page_no,
                "markdown_file": t["markdown_file"],
                "n_rows": t["n_rows"],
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
            "id": standard_id or pdf_stem,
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
def process_one_pdf(pdf_path: Path, out_dir: Path, md_dir: Path):
    try:
        print(f"  → {pdf_path.name}")
        result = build_chunks(pdf_path, out_dir, md_dir)

        out_file = out_dir / f"{pdf_path.stem}.chunks.json"
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        n_sections = sum(1 for c in result["chunks"] if c["chunk_type"] == "section")
        n_tables = len(result["tables"])
        print(f"      ✓ {n_sections} sections, {n_tables} tables → {out_file.name}")
        if n_tables:
            print(f"      ✓ table markdown files in: {md_dir}")
        return True, {"sections": n_sections, "tables": n_tables}

    except Exception as e:
        import traceback
        print(f"      ✗ FAILED: {e}")
        traceback.print_exc()
        return False, {"error": str(e)}


def process_folder(pdf_dir: Path, out_dir: Path, md_dir: Path):
    if not pdf_dir.exists():
        print(f"PDF folder not found: {pdf_dir}")
        print(f"Create it with: mkdir {pdf_dir}")
        return

    pdfs = sorted(pdf_dir.glob("*.pdf"))
    if not pdfs:
        print(f"No PDF files found in: {pdf_dir}")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    md_dir.mkdir(parents=True, exist_ok=True)

    print(f"Found {len(pdfs)} PDF(s) in '{pdf_dir}/'")
    print(f"JSON outputs:       {out_dir}/")
    print(f"Markdown tables in: {md_dir}/\n")

    ok, failed = 0, 0
    for i, pdf_path in enumerate(pdfs, start=1):
        print(f"[{i}/{len(pdfs)}] {pdf_path.name}")
        success, _ = process_one_pdf(pdf_path, out_dir, md_dir)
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
    ap.add_argument("--md-subdir", default=DEFAULT_MD_SUBDIR,
                    help=f"Subfolder under out-dir for table markdown files (default: {DEFAULT_MD_SUBDIR})")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    md_dir = out_dir / args.md_subdir

    if args.file:
        pdf_path = Path(args.file)
        if not pdf_path.exists():
            print(f"File not found: {pdf_path}")
            raise SystemExit(1)
        out_dir.mkdir(parents=True, exist_ok=True)
        md_dir.mkdir(parents=True, exist_ok=True)
        print(f"Processing single file: {pdf_path}")
        success, _ = process_one_pdf(pdf_path, out_dir, md_dir)
        raise SystemExit(0 if success else 1)
    else:
        process_folder(Path(args.pdf_dir), out_dir, md_dir)