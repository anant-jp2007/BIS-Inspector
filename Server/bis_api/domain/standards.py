"""Canonical BIS standard identifiers and title-based classification."""

import re
from typing import Optional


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
