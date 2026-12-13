from __future__ import annotations

import logging
import os
import re
import secrets
import time
import uuid

import bcrypt
import jwt
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .db import Repo

log = logging.getLogger("disha.auth")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN_TTL = 90 * 24 * 3600
_fallback_secret = secrets.token_hex(32)


def jwt_secret() -> str:
    s = os.getenv("JWT_SECRET")
    if not s:
        log.warning("JWT_SECRET is not set; using a temporary secret, logins will not survive a restart")
        return _fallback_secret
    return s


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


def issue_token(user_id: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "iat": now, "exp": now + TOKEN_TTL}, jwt_secret(), algorithm="HS256")


def read_token(token: str) -> str:
    try:
        return jwt.decode(token, jwt_secret(), algorithms=["HS256"])["sub"]
    except jwt.PyJWTError:
        raise HTTPException(401, "Please sign in again.")


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def limit(repo: Repo, key: str, n: int, window_s: int) -> None:
    ok, _left, retry = repo.rate_hit(key, n, window_s)
    if not ok:
        raise HTTPException(429, f"Too many requests. Try again in {retry} seconds.")


class SignupBody(BaseModel):
    email: str
    password: str = Field(min_length=8)
    name: str = Field(min_length=1, max_length=80)


class LoginBody(BaseModel):
    email: str
    password: str


def session_payload(user: dict) -> dict:
    return {"token": issue_token(user["id"]), "user": {"id": user["id"], "email": user["email"], "name": user["name"]}}


def build_auth_router(repo: Repo) -> APIRouter:
    r = APIRouter(prefix="/auth")

    @r.post("/signup")
    def signup(body: SignupBody, request: Request):
        limit(repo, f"signup:{client_ip(request)}", 10, 3600)
        email = body.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Enter a valid email address.")
        if len(body.password.encode()) > 72:
            raise HTTPException(400, "Password must be at most 72 bytes.")
        if repo.get_user_by_email(email):
            raise HTTPException(409, "An account with this email already exists.")
        uid = uuid.uuid4().hex
        try:
            repo.create_user(uid, email, body.name.strip(), hash_password(body.password))
        except Exception:
            raise HTTPException(409, "An account with this email already exists.")
        repo.audit(uid, "auth", "signup", "")
        return session_payload(repo.get_user(uid))

    @r.post("/login")
    def login(body: LoginBody, request: Request):
        email = body.email.strip().lower()
        limit(repo, f"login:{client_ip(request)}:{email}", 10, 900)
        user = repo.get_user_by_email(email)
        if not user or not check_password(body.password, user["password_hash"]):
            raise HTTPException(401, "Wrong email or password.")
        repo.touch_login(user["id"])
        return session_payload(user)

    @r.get("/me")
    def me(request: Request):
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            raise HTTPException(401, "Please sign in.")
        user = repo.get_user(read_token(header[7:]))
        if not user:
            raise HTTPException(401, "Please sign in again.")
        return {"id": user["id"], "email": user["email"], "name": user["name"],
                "onboarded": repo.get_profile(user["id"]) is not None, "consent": repo.has_consent(user["id"])}

    return r


def make_guard(repo: Repo):
    def guard(request: Request):
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            raise HTTPException(401, "Please sign in.")
        uid = read_token(header[7:])
        if not repo.get_user(uid):
            raise HTTPException(401, "Please sign in again.")
        request.state.user_id = uid
    return guard
