"""Look up revisions and superseded standards."""

if "." in __package__:
    from ..domain.standards import normalize_is
    from ..runtime import settings
    from ..services.catalogue import _editions, _standard_lookup
    from ..services.compliance import data_is_demo
    from ..services.standards_data import _find_in_mapping
    from ..services.utils import _json_file
else:
    from domain.standards import normalize_is
    from runtime import settings
    from services.catalogue import _editions, _standard_lookup
    from services.compliance import data_is_demo
    from services.standards_data import _find_in_mapping
    from services.utils import _json_file


def get_revision(is_number: str):
    sid = _standard_lookup(is_number) or normalize_is(is_number)
    editions = _editions(sid)
    record = _find_in_mapping(_json_file(settings.REVISION_JSON), sid) if settings.REVISION_JSON else None
    latest = editions[0] if editions else sid
    status = "Current" if sid == latest else "Superseded by a later edition"
    out = {"is_number": sid, "latest_edition": latest, "editions": editions,
           "status": status, "is_latest": sid == latest, "available": bool(record) or len(editions) > 1}
    if isinstance(record, dict):
        out["data"] = record
        out["status"] = record.get("status") or status
        out["demo"] = bool(record.get("demo") or data_is_demo(settings.REVISION_JSON))
    return out
