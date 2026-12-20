"""Tender storage, analysis, generation, compilation, and downloads."""

from fastapi import APIRouter
from fastapi import Depends
from fastapi import File
from fastapi import HTTPException
from fastapi import UploadFile
from fastapi.responses import FileResponse
from pathlib import Path
from typing import Optional
import asyncio
import json
import re
import subprocess
import uuid

if "." in __package__:
    from ..domain.standards import _base_is, _compact_is, _year_of, normalize_is
    from ..llm.prompts import TENDER_ANALYZE_PROMPT, TENDER_GENERATE_PROMPT
    from ..runtime import GENERATED_DIR, UPLOAD_DIR, log, settings
    from ..schemas.requests import TenderGenerateReq
    from ..services.accounts import (
        DESCENDING,
        _clean_doc,
        _mongo_try,
        _now,
        current_user,
        current_user_optional,
        log_activity,
        mdb,
    )
    from ..services.catalogue import (
        _editions,
        _is_indexed,
        _load_catalogue,
        _qdrant_sid,
        _standard_lookup,
        _std_info,
        _words,
    )
    from ..services.chat import _format_context
    from ..services.compliance import _compliance_summary
    from ..services.llm import _call_llm, _llm_available, _llm_text
    from ..services.retrieval import _hybrid_search, _qdrant_hits_to_dict
    from ..services.revisions import get_revision
    from ..services.search import _evidence, _recommend_core
    from ..services.standards_data import _related_bulk, _standard_metadata
    from ..services.utils import _extract_json
    from ..tenders.coverage import COVERAGE_ROWS, _VAGUE, _tender_clause
    from ..tenders.extraction import _flatten, extract_mentioned_is, extract_pdf_text
    from ..tenders.pdf import _compile_local, _compile_remote, _find_latex
    from ..tenders.rendering import _fallback_tender, _render_latex
else:
    from domain.standards import _base_is, _compact_is, _year_of, normalize_is
    from llm.prompts import TENDER_ANALYZE_PROMPT, TENDER_GENERATE_PROMPT
    from runtime import GENERATED_DIR, UPLOAD_DIR, log, settings
    from schemas.requests import TenderGenerateReq
    from services.accounts import (
        DESCENDING,
        _clean_doc,
        _mongo_try,
        _now,
        current_user,
        current_user_optional,
        log_activity,
        mdb,
    )
    from services.catalogue import (
        _editions,
        _is_indexed,
        _load_catalogue,
        _qdrant_sid,
        _standard_lookup,
        _std_info,
        _words,
    )
    from services.chat import _format_context
    from services.compliance import _compliance_summary
    from services.llm import _call_llm, _llm_available, _llm_text
    from services.retrieval import _hybrid_search, _qdrant_hits_to_dict
    from services.revisions import get_revision
    from services.search import _evidence, _recommend_core
    from services.standards_data import _related_bulk, _standard_metadata
    from services.utils import _extract_json
    from tenders.coverage import COVERAGE_ROWS, _VAGUE, _tender_clause
    from tenders.extraction import _flatten, extract_mentioned_is, extract_pdf_text
    from tenders.pdf import _compile_local, _compile_remote, _find_latex
    from tenders.rendering import _fallback_tender, _render_latex


router = APIRouter()


TENDER_STORE: dict[str, dict] = {}


def _save_tender(record: dict, user: Optional[dict]):
    TENDER_STORE[record["tender_id"]] = record
    doc = {k: v for k, v in record.items()} | {"_id": record["tender_id"], "user_id": user["_id"] if user else None,
                                                "created_at": _now()}
    _mongo_try(lambda db: db.tenders.replace_one({"_id": record["tender_id"]}, doc, upsert=True))


def _load_tender(tender_id: str) -> Optional[dict]:
    rec = TENDER_STORE.get(tender_id)
    if rec:
        return rec
    doc = _mongo_try(lambda db: db.tenders.find_one({"_id": tender_id}))
    if doc:
        rec = _clean_doc(doc)
        rec.pop("id", None)
        TENDER_STORE[tender_id] = rec
    return rec


@router.get("/tenders")
def tenders_list(kind: str = "generated", user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().tenders.find(
        {"user_id": user["_id"], "kind": kind}, {"latex": 0, "evidence": 0}).sort("created_at", DESCENDING).limit(50)]


# -----------------------------------------------------------------------------
# Tender analysis
# -----------------------------------------------------------------------------
def _same_number_variants(is_number: str, limit: int = 6) -> list[str]:
    """Catalogue standards sharing the IS number (other parts/editions), e.g. IS 516:1959 -> IS 516 (Part 1/Sec 1):2021."""
    m = re.match(r"IS(?:/\w+)? (\d+)", normalize_is(is_number))
    if not m:
        return []
    num = m.group(1)
    rx = re.compile(rf"^IS(?:/\w+)? {num}(?:\D|$)")
    hits = [sid for sid in _load_catalogue()["info"] if rx.match(sid)]
    hits.sort(key=lambda x: -(_year_of(x) or 0))
    return hits[:limit]


def _coverage_matrix(text: str, referenced: list[dict], suggestions: list[dict]) -> list[dict]:
    """Requirement -> standard -> evidence -> status. Status: ok / partial / missing."""
    known = [r for r in referenced if r.get("catalogue_id")]
    cited = {_compact_is(_base_is(r["catalogue_id"])) for r in known}
    pool = list(suggestions)
    for rel in _related_bulk([r["catalogue_id"] for r in known], per=40).values():
        pool += [x for x in rel if x["relation"] == "Normative reference" and _compact_is(_base_is(x["is_number"])) not in cited]
    rows = []
    for key, label, types, pattern, query in COVERAGE_ROWS:
        clause = _tender_clause(text, pattern)
        std = next((r for r in known if r.get("type") in types), None) if types else None
        evidence, status, note = None, "missing", ""
        if std:
            qid = _qdrant_sid(std["catalogue_id"])
            if qid and query:
                try:
                    hits = _qdrant_hits_to_dict(_hybrid_search(query, 1, standard_id=qid).points)
                    if hits:
                        ev = _evidence(hits[0])
                        evidence = {"section": ev["section"], "pages": ev["pages"]}
                except Exception:
                    pass
            status = "ok"
            note = "Covered by a cited standard" + ("" if evidence else " (catalogue only; no clause evidence)")
            if not evidence and not std.get("indexed"):
                status = "ok"
        elif clause:
            vague = _VAGUE.search(clause)
            status = "partial" if vague or types else "ok"
            note = (f"Vague wording (“{vague.group(0)}”) — not enforceable" if vague else
                    ("Mentioned in tender but no standard cited" if types else "Stated in tender"))
        else:
            note = "Not addressed in the tender"
        if key == "certification":
            mandatory = [r["catalogue_id"] for r in known if _compliance_summary(r["catalogue_id"]).get("mandatory")]
            if mandatory and status != "ok":
                status = "missing" if not clause else "partial"
                note = f"Compulsory certification applies to {', '.join(mandatory[:3])} but the tender does not require it clearly"
            elif mandatory:
                note = f"Compulsory certification applies to {', '.join(mandatory[:3])}"
        suggestion = None
        if status != "ok" and types:
            sug = next((sgt for sgt in pool if sgt.get("type") in types), None)
            if sug:
                suggestion = {"is_number": sug["is_number"], "title": sug.get("title", "")}
        rows.append({"key": key, "requirement": label, "standard": std["catalogue_id"] if std else None,
                     "evidence": evidence, "clause": clause, "status": status, "note": note, "suggestion": suggestion})
    return rows


@router.post("/tender/analyze")
async def tender_analyze(file: UploadFile = File(...), top_k: int = 6,
                         user: Optional[dict] = Depends(current_user_optional)):
    filename = file.filename or "tender.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported.")
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Uploaded file is empty.")
    size_mb = len(raw) / (1024 * 1024)
    if size_mb > settings.TENDER_MAX_MB:
        raise HTTPException(413, f"File is {size_mb:.1f} MB, over the {settings.TENDER_MAX_MB} MB limit.")

    tender_id = uuid.uuid4().hex[:12]
    stored = UPLOAD_DIR / f"{tender_id}.pdf"
    stored.write_bytes(raw)
    try:
        text, pages = await asyncio.to_thread(extract_pdf_text, stored)
    except Exception as exc:
        raise HTTPException(422, f"Could not read this PDF: {exc}")
    if len(text.strip()) < 200:
        raise HTTPException(422, "This PDF has too little extractable text (it may be a scanned image). OCR is required.")

    # 1. Referenced standards, resolved against the catalogue and the RAG index.
    referenced = []
    for item in extract_mentioned_is(text)[:60]:
        sid = _standard_lookup(item["is_number"])
        entry = dict(item)
        if not sid:
            similar = _same_number_variants(item["is_number"])
            entry |= {"status": "not_in_catalogue", "catalogue_id": None, "title": "", "type": "general",
                      "type_label": "General", "indexed": False, "similar": similar}
        else:
            info = _std_info(sid)
            editions = _editions(sid)
            entry |= {"catalogue_id": sid, "title": info.get("title", ""), "type": info["type"],
                      "type_label": info["type_label"], "indexed": info["indexed"],
                      "status": "indexed" if info["indexed"] else "catalogue_only",
                      "latest_edition": editions[0] if editions else sid,
                      "dated": _year_of(item["is_number"]) is not None}
        referenced.append(entry)

    # 2. Outdated / undated references (catalogue editions + revision dataset).
    outdated, undated = [], []
    for r in referenced:
        if r["status"] == "not_in_catalogue":
            if r.get("similar"):
                outdated.append({"referenced": r["is_number"], "current": ", ".join(r["similar"][:3]),
                                 "message": "This edition is not in the catalogue (likely withdrawn or split into parts); "
                                            f"current related standards: {', '.join(r['similar'][:3])}."})
            continue
        ref_year = _year_of(r["is_number"])
        latest = r["latest_edition"]
        if ref_year is None:
            undated.append({"is_number": r["is_number"], "latest_edition": latest,
                            "message": f"Reference has no edition year; specify the edition (latest in catalogue: {latest})."})
        elif _compact_is(r["is_number"]) != _compact_is(latest) and (_year_of(latest) or 0) > ref_year:
            outdated.append({"referenced": r["is_number"], "current": latest,
                             "message": f"{r['is_number']} has a later edition {latest}; review before publishing."})
        rev = get_revision(r["catalogue_id"])
        data = rev.get("data") or {}
        if data.get("status") and str(data["status"]).lower() in {"withdrawn", "superseded"}:
            outdated.append({"referenced": r["is_number"], "current": data.get("superseded_by") or data.get("current") or "—",
                             "message": f"Marked {data['status']} in the revision records; replaced by {data.get('superseded_by') or data.get('current') or 'a later standard'}.",
                             "demo": rev.get("demo", False)})

    # 3. LLM review of requirements / ambiguities / gaps.
    product, requirements, ambiguities, incomplete = "", [], [], []
    warning = None
    if _llm_available():
        try:
            response, _, _ = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": TENDER_ANALYZE_PROMPT},
                            {"role": "user", "content": text[:18000]}], 2200, settings.TENDER_LLM_TIMEOUT_S, True)
            parsed = _extract_json(_llm_text(response))
            product = str(parsed.get("product") or "")
            requirements = [str(x) for x in parsed.get("requirements", [])][:12]
            ambiguities = [x if isinstance(x, dict) else {"clause": "", "issue": str(x), "suggestion": ""}
                           for x in _flatten(parsed.get("ambiguities", []))][:8]
            incomplete = [x if isinstance(x, dict) else {"area": "", "issue": str(x)}
                          for x in _flatten(parsed.get("incomplete", []))][:8]
        except Exception as exc:
            warning = f"AI review unavailable: {exc}"
    else:
        warning = "LLM key not configured; requirement review skipped."
    for u in undated:
        ambiguities.append({"clause": u["is_number"], "issue": "Standard cited without edition year.",
                            "suggestion": f"Cite the edition, e.g. {u['latest_edition']}."})

    # 4. Suggested additional standards: recommendations not referenced + allied standards of referenced ones.
    referenced_compact = {_compact_is(_base_is(r["catalogue_id"] or r["is_number"])) for r in referenced}
    suggestions: list[dict] = []
    query = (product + ". " + " ".join(requirements)).strip(". ") or text[:1500]
    try:
        rec = await _recommend_core(query, "en", top_k)
        for r in rec["recommendations"]:
            if _compact_is(_base_is(r["is_number"])) not in referenced_compact:
                suggestions.append(r | {"why": "Relevant to the tender requirements but not referenced."})
    except Exception as exc:
        warning = (warning + " " if warning else "") + f"Recommendation search unavailable: {exc}"
    known_ids = [r["catalogue_id"] for r in referenced if r["catalogue_id"]]
    tender_words = set(_words(text[:20000]))
    allied_missing = []
    for src, rel in _related_bulk(known_ids, per=20).items():
        src_dept = (_std_info(src).get("dept") or "")
        for x in rel:
            x_info = _std_info(x["is_number"])
            # Graph edges can be noisy: keep allied standards from the same department or sharing vocabulary.
            relevant = (x_info.get("dept") and x_info.get("dept") == src_dept) or len(set(_words(x.get("title", ""))) & tender_words) >= 2
            if relevant and x["relation"] == "Normative reference" and _compact_is(_base_is(x["is_number"])) not in referenced_compact \
                    and not any(a["is_number"] == x["is_number"] for a in allied_missing):
                allied_missing.append(x | {"required_by": src,
                                           "why": f"Normative reference of {src}, not cited in the tender."})

    coverage = await asyncio.to_thread(_coverage_matrix, text, referenced, suggestions)

    report = {
        "coverage": coverage,
        "tender_id": tender_id, "kind": "analysis", "filename": filename, "pages": pages,
        "char_count": len(text), "pdf_path": str(stored), "product": product,
        "mentioned_standards": referenced,
        "missing_standards": suggestions[:top_k],
        "allied_missing": allied_missing[:12],
        "requirements": requirements, "ambiguities": ambiguities, "incomplete": incomplete,
        "revision_warnings": outdated, "undated_references": undated,
        "summary": {
            "total_mentioned": len(referenced),
            "indexed": sum(1 for r in referenced if r["status"] == "indexed"),
            "catalogue_only": sum(1 for r in referenced if r["status"] == "catalogue_only"),
            "not_in_catalogue": sum(1 for r in referenced if r["status"] == "not_in_catalogue"),
            "missing_count": len(suggestions[:top_k]) + len(allied_missing[:12]),
            "requirements": len(requirements), "ambiguities": len(ambiguities),
            "incomplete": len(incomplete), "revision_warnings": len(outdated),
        },
        "warning": warning,
    }
    _save_tender(report, user)
    log_activity(user, "analysis", f"Analyzed tender: {filename}", tender_id)
    return report


@router.get("/tender/{tender_id}")
def tender_get(tender_id: str):
    record = _load_tender(tender_id)
    if not record:
        raise HTTPException(404, "Tender not found.")
    return record


# -----------------------------------------------------------------------------
# Tender generation + LaTeX + PDF
# -----------------------------------------------------------------------------
@router.post("/tender/generate")
async def tender_generate(req: TenderGenerateReq, user: Optional[dict] = Depends(current_user_optional)):
    if not req.selected_standards:
        raise HTTPException(400, "Select at least one Indian Standard before generating the tender.")
    sids: list[str] = []
    for value in req.selected_standards[:15]:
        sid = _standard_lookup(value) or normalize_is(value)
        if sid not in sids:
            sids.append(sid)
    meta = _standard_metadata(sids)
    standards = [{"is_number": sid, "title": (meta.get(sid) or {}).get("title", ""),
                  "type": (meta.get(sid) or {}).get("type", "general"),
                  "type_label": (meta.get(sid) or {}).get("type_label", "General"),
                  "indexed": _is_indexed(sid), "compliance": _compliance_summary(sid)} for sid in sids]

    evidence = []
    query = " ".join([req.title, req.requirements, req.testing]).strip() or "technical requirements"
    for sid in sids:
        qid = _qdrant_sid(sid)
        if not qid:
            continue
        try:
            result = await asyncio.to_thread(_hybrid_search, query, 3, qid)
            evidence.extend(_qdrant_hits_to_dict(result.points))
        except Exception as exc:
            log.warning("tender evidence retrieval failed for %s: %s", sid, exc)

    provider = model = None
    warning = None
    if _llm_available():
        prompt = ("Procurement inputs:\n" + json.dumps(req.model_dump(exclude={"draft_id"}), ensure_ascii=False, indent=2)
                  + "\n\nSelected standards (CATALOGUE ONLY = full text not indexed):\n"
                  + "\n".join(f"- {s['is_number']} | {s['title']} | {s['type_label']} | {'indexed' if s['indexed'] else 'CATALOGUE ONLY'}"
                              + (" | BIS certification record available" if s["compliance"]["available"] else "") for s in standards)
                  + "\n\nRetrieved evidence excerpts:\n" + _format_context(evidence[:16]))
        try:
            response, provider, model = await asyncio.to_thread(
                _call_llm, [{"role": "system", "content": TENDER_GENERATE_PROMPT}, {"role": "user", "content": prompt}],
                3500, settings.TENDER_LLM_TIMEOUT_S, True)
            generated = _extract_json(_llm_text(response))
            if not generated.get("sections"):
                raise ValueError("model returned no sections")
        except Exception as exc:
            log.warning("tender generation LLM failed: %s", exc)
            warning = "AI drafting unavailable; a standard template was used."
            generated = _fallback_tender(req, standards)
    else:
        generated = _fallback_tender(req, standards)

    tender_id = uuid.uuid4().hex[:12]
    latex = _render_latex(req, generated, standards, tender_id)
    tex_path = GENERATED_DIR / f"{tender_id}.tex"
    tex_path.write_text(latex, encoding="utf-8")
    record = {
        "tender_id": tender_id, "kind": "generated", "title": req.title, "organization": req.organization,
        "input": req.model_dump(), "standards": standards, "generated": generated, "latex": latex,
        "tex_path": str(tex_path), "provider": provider, "model": model, "pdf_available": False,
        "evidence": [_evidence(h) | {"standard_id": h["standard_id"]} for h in evidence[:16]], "warning": warning,
    }
    _save_tender(record, user)
    if user and req.draft_id:
        _mongo_try(lambda db: db.projects.update_one({"_id": req.draft_id, "user_id": user["_id"]},
                                                     {"$set": {"tender_id": tender_id, "status": "generated", "updated_at": _now()}}))
    log_activity(user, "tender", f"Generated tender: {req.title}", tender_id)
    return record


@router.put("/tender/{tender_id}/latex")
def tender_update_latex(tender_id: str, body: dict, user: Optional[dict] = Depends(current_user_optional)):
    record = _load_tender(tender_id)
    if not record:
        raise HTTPException(404, "Tender not found.")
    latex = str(body.get("latex") or "")
    if "\\begin{document}" not in latex:
        raise HTTPException(400, "LaTeX must contain \\begin{document}.")
    record["latex"] = latex
    record["pdf_available"] = False
    _save_tender(record, user) if user else TENDER_STORE.__setitem__(tender_id, record)
    return {"ok": True}


@router.post("/tender/{tender_id}/compile")
async def tender_compile(tender_id: str, user: Optional[dict] = Depends(current_user_optional)):
    record = _load_tender(tender_id)
    if not record:
        raise HTTPException(404, "Tender not found.")
    compiler, kind = _find_latex()
    if not compiler and not settings.LATEX_REMOTE:
        return {"available": False, "latex": record["latex"],
                "message": "No LaTeX engine found. Install MiKTeX (pdflatex), place tectonic.exe in bis_api/bin, "
                           "or set LATEX_REMOTE=true in bis_api/.env to compile on texlive.net."}
    work = GENERATED_DIR / tender_id
    work.mkdir(exist_ok=True)
    local_tex = work / f"{tender_id}.tex"
    local_tex.write_text(record["latex"], encoding="utf-8")
    pdf_path = work / f"{tender_id}.pdf"
    try:
        try:
            await _compile_local(compiler, kind, work, local_tex)
        except Exception as local_exc:
            if not settings.LATEX_REMOTE:
                raise
            log.warning("local LaTeX failed (%s); falling back to texlive.net", str(local_exc)[:200])
            await asyncio.to_thread(_compile_remote, record["latex"], pdf_path)
        if not pdf_path.exists():
            raise RuntimeError("LaTeX compiler completed but no PDF was produced")
        record["pdf_path"] = str(pdf_path)
        record["pdf_available"] = True
        _save_tender(record, user) if user else _mongo_try(lambda db: db.tenders.update_one(
            {"_id": tender_id}, {"$set": {"pdf_path": str(pdf_path), "pdf_available": True}}))
        log_activity(user, "pdf", f"Compiled PDF: {record.get('title', tender_id)}", tender_id)
        return {"available": True, "tender_id": tender_id, "pdf_url": f"/tender/{tender_id}/pdf"}
    except subprocess.TimeoutExpired:
        return {"available": False, "message": "LaTeX compilation timed out (MiKTeX may be waiting to install a package)."}
    except Exception as exc:
        return {"available": False, "message": str(exc)}


@router.get("/tender/{tender_id}/pdf")
def tender_pdf(tender_id: str, download: bool = False):
    record = _load_tender(tender_id)
    if not record or not record.get("pdf_available"):
        raise HTTPException(404, "Compiled PDF not available.")
    path = Path(record["pdf_path"])
    if not path.exists():
        raise HTTPException(404, "Compiled PDF file not found.")
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", record.get("title") or tender_id)[:60] + ".pdf"
    return FileResponse(path, media_type="application/pdf", filename=name,
                        content_disposition_type="attachment" if download else "inline")


@router.get("/tender/{tender_id}/source")
def tender_source(tender_id: str):
    record = _load_tender(tender_id)
    if not record or record.get("kind") != "analysis" or not record.get("pdf_path"):
        raise HTTPException(404, "Uploaded PDF not available.")
    return FileResponse(record["pdf_path"], media_type="application/pdf", content_disposition_type="inline")
