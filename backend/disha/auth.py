from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
import smtplib
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import bcrypt
import jwt
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .db import Repo

log = logging.getLogger("disha.auth")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
TOKEN_TTL = 90 * 24 * 3600
RESET_TTL_SECONDS = 15 * 60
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


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def _send_reset_email(to_email: str, code: str) -> None:
    host = os.getenv("SMTP_HOST")
    if not host:
        return
    port = int(os.getenv("SMTP_PORT", "587"))
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD")
    sender = os.getenv("SMTP_FROM", user or "no-reply@disha.local")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to_email, "DISHA AI: Password reset code"
    msg.set_content(
        f"Your DISHA AI password reset code is: {code}\n\n"
        "This code expires in 15 minutes. If you did not request a reset, you can ignore this email."
    )
    with smtplib.SMTP(host, port, timeout=15) as s:
        s.starttls()
        if user:
            s.login(user, password or "")
        s.send_message(msg)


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


class ChangePasswordBody(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8)


class ForgotPasswordBody(BaseModel):
    email: str


class ResetPasswordBody(BaseModel):
    email: str
    code: str = Field(min_length=4, max_length=32)
    new_password: str = Field(min_length=8)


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

    @r.post("/change-password")
    def change_password(body: ChangePasswordBody, request: Request):
        header = request.headers.get("authorization", "")
        if not header.lower().startswith("bearer "):
            raise HTTPException(401, "Please sign in.")
        uid = read_token(header[7:])
        user = repo.get_user(uid)
        if not user:
            raise HTTPException(401, "Please sign in again.")
        if not check_password(body.current_password, user["password_hash"]):
            raise HTTPException(400, "Current password is incorrect.")
        if len(body.new_password.encode()) > 72:
            raise HTTPException(400, "Password must be at most 72 bytes.")
        if body.current_password == body.new_password:
            raise HTTPException(400, "Choose a new password different from your current one.")
        repo.update_password(uid, hash_password(body.new_password))
        repo.audit(uid, "auth", "password_changed", "")
        return {"ok": True}

    @r.post("/forgot-password")
    def forgot_password(body: ForgotPasswordBody, request: Request):
        email = body.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(400, "Enter a valid email address.")
        limit(repo, f"forgot:{client_ip(request)}:{email}", 5, 900)
        user = repo.get_user_by_email(email)
        smtp_ready = bool(os.getenv("SMTP_HOST"))
        if not user:
            return {
                "ok": True,
                "emailed": smtp_ready,
                "message": "If an account exists for that email, a reset code has been sent.",
            }
        code = f"{secrets.randbelow(900000) + 100000}"
        expires = (datetime.now(timezone.utc) + timedelta(seconds=RESET_TTL_SECONDS)).isoformat(timespec="seconds")
        repo.create_password_reset(user["id"], _hash_code(code), expires)
        if smtp_ready:
            try:
                _send_reset_email(user["email"], code)
            except Exception as exc:
                log.warning("Failed to send password reset email: %s", exc)
                raise HTTPException(500, "Could not send the reset email right now.")
            return {
                "ok": True,
                "emailed": True,
                "message": "A 6-digit reset code was sent to your email.",
            }
        return {
            "ok": True,
            "emailed": False,
            "dev_code": code,
            "message": "Email delivery is not configured on this server. Use the code below to reset your password.",
        }

    @r.post("/reset-password")
    def reset_password(body: ResetPasswordBody, request: Request):
        email = body.email.strip().lower()
        limit(repo, f"reset:{client_ip(request)}:{email}", 10, 900)
        if len(body.new_password.encode()) > 72:
            raise HTTPException(400, "Password must be at most 72 bytes.")
        user = repo.get_user_by_email(email)
        row = repo.latest_password_reset(user["id"]) if user else None
        if not row:
            raise HTTPException(400, "Invalid or expired reset code.")
        expires_at = datetime.fromisoformat(row["expires_at"])
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > expires_at:
            raise HTTPException(400, "This reset code has expired. Request a new one.")
        if not secrets.compare_digest(_hash_code(body.code), row["code_hash"]):
            raise HTTPException(400, "Invalid or expired reset code.")
        repo.update_password(user["id"], hash_password(body.new_password))
        repo.mark_password_reset_used(row["id"])
        repo.audit(user["id"], "auth", "password_reset", "")
        return {"ok": True}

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
