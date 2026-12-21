"""Coverage categories and matching rules for tender clauses."""

import re
from typing import Optional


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
