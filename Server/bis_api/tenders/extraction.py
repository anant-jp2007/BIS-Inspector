"""Read tender PDFs and collect cited standards."""

import re
from pathlib import Path

try:
    import pymupdf
except ImportError:
    import fitz as pymupdf

if "." in __package__:
    from ..domain.standards import IS_REGEX_STRICT, normalize_is
else:
    from domain.standards import IS_REGEX_STRICT, normalize_is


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
