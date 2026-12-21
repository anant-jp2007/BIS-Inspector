"""Sign-up, sign-in, and session account endpoints."""

from fastapi import APIRouter
from fastapi import Depends
from fastapi import HTTPException
import re
import uuid

if "." in __package__:
    from ..schemas.requests import LoginReq, SignupReq
    from ..services.accounts import (
        DuplicateKeyError,
        _make_token,
        _normalize_email,
        _now,
        _public_user,
        bcrypt,
        current_user,
        log_activity,
        mdb,
    )
else:
    from schemas.requests import LoginReq, SignupReq
    from services.accounts import (
        DuplicateKeyError,
        _make_token,
        _normalize_email,
        _now,
        _public_user,
        bcrypt,
        current_user,
        log_activity,
        mdb,
    )


router = APIRouter()


@router.post("/auth/signup")
def auth_signup(req: SignupReq):
    email = _normalize_email(req.email)
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(400, "Enter a valid email address.")
    db = mdb()
    user = {"_id": uuid.uuid4().hex[:16], "name": req.name.strip() or email.split("@")[0], "email": email,
            "organization": req.organization.strip(),
            "password_hash": bcrypt.hashpw(req.password.encode(), bcrypt.gensalt()).decode(),
            "token_version": 0, "basket": [], "created_at": _now()}
    try:
        db.users.insert_one(user)
    except DuplicateKeyError:
        raise HTTPException(409, "An account with this email already exists. Please sign in.")
    log_activity(user, "auth", "Account created")
    return {"token": _make_token(user), "user": _public_user(user)}


@router.post("/auth/login")
def auth_login(req: LoginReq):
    db = mdb()
    user = db.users.find_one({"email": _normalize_email(req.email)})
    if not user or not bcrypt.checkpw(req.password.encode(), user["password_hash"].encode()):
        raise HTTPException(401, "Incorrect email or password.")
    log_activity(user, "auth", "Signed in")
    return {"token": _make_token(user), "user": _public_user(user)}


@router.post("/auth/logout")
def auth_logout(user: dict = Depends(current_user)):
    mdb().users.update_one({"_id": user["_id"]}, {"$inc": {"token_version": 1}})
    log_activity(user, "auth", "Signed out")
    return {"ok": True}


@router.get("/auth/me")
def auth_me(user: dict = Depends(current_user)):
    return {"user": _public_user(user)}
