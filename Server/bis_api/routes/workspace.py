"""Dashboard, saved chat history, baskets, projects, and activity endpoints."""

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException

if "." in __package__:
    from ..schemas.requests import BasketReq, DraftReq
    from ..services.accounts import (
        DESCENDING,
        _clean_doc,
        _now,
        _public_user,
        current_user,
        log_activity,
        mdb,
    )
    from ..services.catalogue import _std_info
else:
    from schemas.requests import BasketReq, DraftReq
    from services.accounts import (
        DESCENDING,
        _clean_doc,
        _now,
        _public_user,
        current_user,
        log_activity,
        mdb,
    )
    from services.catalogue import _std_info


router = APIRouter()


@router.get("/dashboard")
def dashboard(user: dict = Depends(current_user)):
    db, uid = mdb(), user["_id"]
    chats = [_clean_doc(x) for x in db.chat_sessions.find({"user_id": uid}).sort("updated_at", DESCENDING).limit(6)]
    tenders = [_clean_doc(x) for x in db.tenders.find(
        {"user_id": uid, "kind": "generated"},
        {"latex": 0, "generated": 0, "evidence": 0}).sort("created_at", DESCENDING).limit(6)]
    analyses = [_clean_doc(x) for x in db.tenders.find(
        {"user_id": uid, "kind": "analysis"},
        {"filename": 1, "summary": 1, "created_at": 1, "tender_id": 1, "product": 1}).sort("created_at", DESCENDING).limit(5)]
    drafts = [_clean_doc(x) for x in db.projects.find({"user_id": uid, "kind": "draft"}).sort("updated_at", DESCENDING).limit(5)]
    searches = [_clean_doc(x) for x in db.searches.find({"user_id": uid}).sort("created_at", DESCENDING).limit(8)]
    viewed, recent_standards = set(), []
    for a in db.activity.find({"user_id": uid, "kind": {"$in": ["view_standard", "basket_add"]}}).sort("created_at", DESCENDING).limit(40):
        if a.get("ref") and a["ref"] not in viewed:
            viewed.add(a["ref"])
            info = _std_info(a["ref"])
            recent_standards.append({"is_number": a["ref"], "title": info.get("title", ""),
                                     "type": info["type"], "type_label": info["type_label"], "indexed": info["indexed"]})
        if len(recent_standards) >= 8:
            break
    activity = [_clean_doc(x) for x in db.activity.find({"user_id": uid}).sort("created_at", DESCENDING).limit(12)]
    fresh = db.users.find_one({"_id": uid}) or user
    return {
        "user": _public_user(fresh), "chats": chats, "tenders": tenders, "analyses": analyses, "drafts": drafts,
        "searches": searches, "recent_standards": recent_standards, "activity": activity,
        "basket": fresh.get("basket", []),
        "counts": {"chats": db.chat_sessions.count_documents({"user_id": uid}),
                   "tenders": db.tenders.count_documents({"user_id": uid, "kind": "generated"}),
                   "analyses": db.tenders.count_documents({"user_id": uid, "kind": "analysis"}),
                   "searches": db.searches.count_documents({"user_id": uid})},
    }


@router.get("/chats")
def chats_list(user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().chat_sessions.find({"user_id": user["_id"]}).sort("updated_at", DESCENDING).limit(50)]


@router.get("/chats/{session_id}")
def chats_get(session_id: str, user: dict = Depends(current_user)):
    db = mdb()
    session = db.chat_sessions.find_one({"_id": session_id, "user_id": user["_id"]})
    if not session:
        raise HTTPException(404, "Chat not found.")
    msgs = [_clean_doc(m) for m in db.messages.find({"session_id": session_id}).sort("created_at", 1)]
    return {"session": _clean_doc(session), "messages": msgs}


@router.delete("/chats/{session_id}")
def chats_delete(session_id: str, user: dict = Depends(current_user)):
    db = mdb()
    res = db.chat_sessions.delete_one({"_id": session_id, "user_id": user["_id"]})
    if res.deleted_count:
        db.messages.delete_many({"session_id": session_id})
    return {"ok": bool(res.deleted_count)}


_BASKET_FIELDS = ("is_number", "title", "type", "type_label", "year", "indexed", "reason", "dept", "committee",
                  "confidence", "matched_section", "latest_edition")


@router.get("/basket")
def basket_get(user: dict = Depends(current_user)):
    fresh = mdb().users.find_one({"_id": user["_id"]}) or {}
    return {"items": fresh.get("basket", [])}


@router.put("/basket")
def basket_put(req: BasketReq, user: dict = Depends(current_user)):
    items, seen = [], set()
    for it in req.items[:30]:
        sid = it.get("is_number")
        if not sid or sid in seen:
            continue
        seen.add(sid)
        items.append({k: it.get(k) for k in _BASKET_FIELDS if k in it})
    db = mdb()
    before = {x.get("is_number") for x in (db.users.find_one({"_id": user["_id"]}) or {}).get("basket", [])}
    db.users.update_one({"_id": user["_id"]}, {"$set": {"basket": items}})
    for sid in seen - before:
        log_activity(user, "basket_add", f"Added {sid} to tender basket", sid)
    for sid in before - seen:
        log_activity(user, "basket_remove", f"Removed {sid} from tender basket", sid)
    return {"items": items}


@router.get("/projects")
def projects_list(user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().projects.find({"user_id": user["_id"]}).sort("updated_at", DESCENDING).limit(30)]


@router.get("/projects/{project_id}")
def projects_get(project_id: str, user: dict = Depends(current_user)):
    doc = mdb().projects.find_one({"_id": project_id, "user_id": user["_id"]})
    if not doc:
        raise HTTPException(404, "Draft not found.")
    return _clean_doc(doc)


@router.put("/projects/{project_id}")
def projects_put(project_id: str, req: DraftReq, user: dict = Depends(current_user)):
    db = mdb()
    existing = db.projects.find_one({"_id": project_id, "user_id": user["_id"]})
    title = req.title or req.data.get("title") or "Untitled tender draft"
    db.projects.update_one(
        {"_id": project_id, "user_id": user["_id"]},
        {"$set": {"kind": "draft", "title": title, "data": req.data, "updated_at": _now()},
         "$setOnInsert": {"created_at": _now()}},
        upsert=True)
    if not existing:
        log_activity(user, "draft", f"Started tender draft: {title}", project_id)
    return {"id": project_id, "title": title}


@router.delete("/projects/{project_id}")
def projects_delete(project_id: str, user: dict = Depends(current_user)):
    return {"ok": bool(mdb().projects.delete_one({"_id": project_id, "user_id": user["_id"]}).deleted_count)}


@router.get("/activity")
def activity_list(limit: int = 50, user: dict = Depends(current_user)):
    return [_clean_doc(x) for x in mdb().activity.find({"user_id": user["_id"]}).sort("created_at", DESCENDING).limit(min(limit, 200))]
