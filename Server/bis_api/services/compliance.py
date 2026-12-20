"""Load and resolve BIS certification records."""

from pathlib import Path
from typing import Optional
import json
import re

if "." in __package__:
    from ..domain.standards import normalize_is
    from ..runtime import BASE_DIR, DATA_DIR, log, settings
    from ..services.utils import _json_file
else:
    from domain.standards import normalize_is
    from runtime import BASE_DIR, DATA_DIR, log, settings
    from services.utils import _json_file


# --- BIS certification data (scraped from bis.gov.in; data/certificates/*.json) ------
_CERT_INDEX: dict[tuple, list[dict]] = {}
_CERT_LOADED = False
_CERT_RX = re.compile(
    r"IS\s*(?:/\s*(?:IEC|ISO)\s*)?[\s:/-]*(?P<num>\d{1,6})"
    r"(?:[\s:(,-]*(?:Part|Pt)?[\s.:-]*(?P<part>\d+)(?:\s*(?:&|and)\s*\d+)?)?"
    r"(?:[\s:/),-]*(?:Sec(?:tion)?)[\s.:-]*(?P<sec>\d+))?",
    re.I,
)


def _cert_key(is_text: str) -> Optional[tuple]:
    """(number, part, section) — edition-independent key used to match certification lists."""
    t = str(is_text or "").replace("_", " ")
    m = _CERT_RX.search(t)
    if not m:
        return None
    part = m.group("part")
    # 'IS 1417: 2016' -> the digits after ':' are a year, not a part
    if part and len(part) == 4 and not re.search(r"Part|Pt|\(|-\s*\d", t[m.start("num"):m.start("part")], re.I):
        part = None
    # IEC style 'IS 302-2-76' -> part 2 sec 76
    iec = re.match(r"IS\s*(\d+)-(\d+)-(\d+)", t.strip(), re.I)
    if iec:
        return (iec.group(1), iec.group(2), iec.group(3))
    return (m.group("num"), part, m.group("sec") if part else None)


def _cert_dirs() -> list[Path]:
    dirs = []
    if settings.CERT_DIR:
        dirs.append(Path(settings.CERT_DIR) if Path(settings.CERT_DIR).is_absolute() else BASE_DIR / settings.CERT_DIR)
    dirs.append(DATA_DIR / "certificates")
    return [d for d in dirs if d.exists()]


def _load_certificates() -> None:
    global _CERT_LOADED
    if _CERT_LOADED:
        return
    _CERT_LOADED = True
    recs: list[tuple[str, dict]] = []
    for d in _cert_dirs()[:1]:
        for f in sorted(d.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception as exc:
                log.warning("cannot read %s: %s", f, exc)
                continue
            name = f.stem.lower()
            src = data.get("source_url")
            if "hallmark" in name:
                for x in data.get("standards", []):
                    recs.append((x.get("is_number"), {"scheme": "Hallmarking", "kind": "hallmarking", "mandatory": True,
                                                      "product": x.get("title"), "source_url": src}))
            elif "scheme1" in name:
                for c in data.get("categories", []):
                    cat = re.sub(r"\s+", " ", c.get("category") or "").strip()
                    denotified = "de-notified" in cat.lower() or "denotified" in cat.lower()
                    for x in c.get("products", []):
                        recs.append((x.get("is_number"), {"scheme": "Scheme-I (ISI Mark, compulsory)", "kind": "isi",
                                                          "mandatory": not denotified, "denotified": denotified,
                                                          "category": re.sub(r"\s*De-notified.*", "", cat, flags=re.I).strip(),
                                                          "product": x.get("product_name"), "source_url": src}))
            elif "scheme2" in name:
                for sec in data.get("sections", []):
                    for x in sec.get("products", []):
                        recs.append((x.get("is_number"), {"scheme": "Scheme-II (Compulsory Registration, CRS)", "kind": "crs",
                                                          "mandatory": True, "category": x.get("product_category"),
                                                          "product": x.get("title"), "order": (x.get("notification") or "")[:300],
                                                          "group": sec.get("section"), "source_url": src}))
            elif "schemeiv" in name:
                for x in data.get("products", []):
                    orders = "; ".join(o.get("name") for o in x.get("orders", []) if o.get("name"))
                    for ref in x.get("referenced_standards", []):
                        recs.append((ref.get("is_number"), {"scheme": "Scheme-IV (material certification)", "kind": "scheme4",
                                                            "mandatory": True, "product": x.get("product"),
                                                            "order": orders, "source_url": src}))
            elif "scheme_x" in name:
                for sec in data.get("sections", []):
                    for x in sec.get("products", []):
                        recs.append((x.get("indian_standards"), {"scheme": "Scheme-X (certification)", "kind": "scheme_x",
                                                                 "mandatory": True, "category": x.get("product_category"),
                                                                 "product": x.get("title_of_standard"),
                                                                 "requirement": x.get("specific_requirement"),
                                                                 "order": (x.get("notification") or "")[:300], "source_url": src}))
    for is_text, rec in recs:
        key = _cert_key(is_text)
        if not key:
            continue
        rec["listed_as"] = re.sub(r"\s+", " ", str(is_text)).strip()
        _CERT_INDEX.setdefault(key, []).append(rec)
        extra = re.search(r"Part\s*\d+\s*(?:&|and)\s*(\d+)", str(is_text), re.I)
        if extra:
            _CERT_INDEX.setdefault((key[0], extra.group(1), None), []).append(rec)
    log.info("certification data: %d records, %d standards", len(recs), len(_CERT_INDEX))


def _compliance_records(sid: str) -> list[dict]:
    _load_certificates()
    key = _cert_key(normalize_is(sid))
    if not key:
        return []
    num, part, sec = key
    for k in [(num, part, sec), (num, part, None), (num, None, None)]:
        if k in _CERT_INDEX:
            return _CERT_INDEX[k]
    return []


def _compliance_record(sid: str) -> Optional[dict]:
    recs = _compliance_records(sid)
    if not recs:
        return None
    active = [r for r in recs if r.get("mandatory")]
    kinds = {r["kind"] for r in active}
    primary = (active or recs)[0]
    return {
        "product": primary.get("product"),
        "bis_certification": {"scheme": primary["scheme"], "mandatory": bool(active), "order": primary.get("order")},
        "crs": "crs" in kinds,
        "hallmarking": "hallmarking" in kinds,
        "denotified": bool(recs) and not active,
        "schemes": sorted({r["scheme"] for r in recs}),
        "records": recs[:12],
    }


def _compliance_summary(sid: str) -> dict:
    rec = _compliance_record(sid)
    if not rec:
        return {"available": False}
    return {"available": True, "bis_certification": rec["bis_certification"], "crs": rec["crs"],
            "hallmarking": rec["hallmarking"], "mandatory": rec["bis_certification"]["mandatory"],
            "denotified": rec["denotified"], "schemes": rec["schemes"]}


def data_is_demo(path_value: str) -> bool:
    return bool(_json_file(path_value).get("_demo"))
