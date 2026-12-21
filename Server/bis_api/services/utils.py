"""Small helpers shared by search, chat, and tender workflows."""

from pathlib import Path
import json
import re

if "." in __package__:
    from ..runtime import BASE_DIR, log
    from ..services.catalogue import LANG_NAMES, _SCRIPTS
else:
    from runtime import BASE_DIR, log
    from services.catalogue import LANG_NAMES, _SCRIPTS


def _detect_lang(text: str) -> str:
    counts = {code: sum(1 for ch in text if lo <= ch <= hi) for code, lo, hi in _SCRIPTS}
    code, n = max(counts.items(), key=lambda kv: kv[1])
    return code if n >= 3 else "en"


def _lang(code: str) -> str:
    return LANG_NAMES.get((code or "en").lower(), code or "English")


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.I)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < start:
        raise ValueError("model did not return JSON")
    return json.loads(text[start : end + 1])


def _json_file(path_value: str) -> dict:
    candidate = Path(path_value) if path_value else None
    if candidate is None:
        return {}
    if not candidate.is_absolute():
        candidate = BASE_DIR / candidate
    if not candidate.exists():
        return {}
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        log.warning("could not read %s: %s", candidate, exc)
        return {}
