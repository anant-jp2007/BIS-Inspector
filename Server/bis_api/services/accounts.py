"""MongoDB persistence, authentication dependencies, and activity logging."""

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from fastapi import Depends
from fastapi import HTTPException
from fastapi import Header
from typing import Optional
import threading
import time

if "." in __package__:
    from ..runtime import log, settings
else:
    from runtime import log, settings


try:
    import bcrypt
    import jwt
    from pymongo import DESCENDING, MongoClient
    from pymongo.errors import DuplicateKeyError, PyMongoError
except ImportError:  # auth/persistence endpoints report 503 until installed
    bcrypt = jwt = MongoClient = None
    DESCENDING = -1
    DuplicateKeyError = PyMongoError = Exception


_mongo_db = None
_MONGO_LOCK = threading.Lock()
_MONGO_FAIL = {"t": 0.0, "err": ""}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def mdb():
    """Mongo database handle. Raises 503 if Mongo/pymongo is unavailable."""
    global _mongo_db
    if MongoClient is None:
        raise HTTPException(503, "Persistence unavailable: install pymongo, bcrypt and pyjwt.")
    if _mongo_db is None and time.time() - _MONGO_FAIL["t"] < 15:
        raise HTTPException(503, f"MongoDB unavailable: {_MONGO_FAIL['err']}")
    if _mongo_db is None:
        with _MONGO_LOCK:
            if _mongo_db is None:
                try:
                    client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=2500)
                    client.admin.command("ping")
                    db = client[settings.MONGO_DB]
                    db.users.create_index("email", unique=True)
                    db.chat_sessions.create_index([("user_id", 1), ("updated_at", -1)])
                    db.messages.create_index([("session_id", 1), ("created_at", 1)])
                    db.tenders.create_index([("user_id", 1), ("created_at", -1)])
                    db.projects.create_index([("user_id", 1), ("updated_at", -1)])
                    db.activity.create_index([("user_id", 1), ("created_at", -1)])
                    db.searches.create_index([("user_id", 1), ("created_at", -1)])
                    _mongo_db = db
                except Exception as exc:
                    _MONGO_FAIL.update(t=time.time(), err=str(exc)[:120])
                    raise HTTPException(503, f"MongoDB unavailable: {exc}")
    return _mongo_db


def _mongo_try(fn, default=None):
    """Run a best-effort persistence call; never break the main request."""
    try:
        return fn(mdb())
    except HTTPException:
        return default
    except Exception as exc:
        log.warning("mongo write failed: %s", exc)
        return default


def _clean_doc(doc: Optional[dict]) -> Optional[dict]:
    if not doc:
        return doc
    out = {}
    for k, v in doc.items():
        if k == "_id":
            out["id"] = str(v)
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    return out


def _public_user(u: dict) -> dict:
    return {"id": u["_id"], "name": u.get("name", ""), "email": u["email"],
            "organization": u.get("organization", ""), "created_at": u["created_at"].isoformat() if isinstance(u.get("created_at"), datetime) else u.get("created_at")}


def _make_token(user: dict) -> str:
    payload = {"sub": user["_id"], "tv": user.get("token_version", 0),
               "exp": _now() + timedelta(days=settings.JWT_DAYS)}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def current_user_optional(authorization: Optional[str] = Header(default=None)) -> Optional[dict]:
    if not authorization or not authorization.lower().startswith("bearer ") or jwt is None:
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except Exception:
        return None
    try:
        user = mdb().users.find_one({"_id": payload.get("sub")})
    except HTTPException:
        return None
    if not user or user.get("token_version", 0) != payload.get("tv", 0):
        return None
    return user


def current_user(user: Optional[dict] = Depends(current_user_optional)) -> dict:
    if not user:
        raise HTTPException(401, "Please sign in.")
    return user


def log_activity(user: Optional[dict], kind: str, label: str, ref: Optional[str] = None, meta: Optional[dict] = None):
    if not user:
        return
    recent = _mongo_try(lambda db: db.activity.find_one({
        "user_id": user["_id"], "kind": kind, "label": label[:200], "created_at": {"$gte": _now() - timedelta(seconds=60)}}))
    if recent:
        return
    _mongo_try(lambda db: db.activity.insert_one({
        "user_id": user["_id"], "kind": kind, "label": label[:200], "ref": ref,
        "meta": meta or {}, "created_at": _now(),
    }))


def _normalize_email(email: str) -> str:
    return (email or "").strip().lower()
