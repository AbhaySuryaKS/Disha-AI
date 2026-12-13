"""Adoption timeline (report 5.5): six first steps, each with a due date counted from the first statement upload.
Whether a step is done comes from the user's own profile and statements, never from a button they could click."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from ..db import Repo
from ..wellness.context import compute_metrics, load_context
from ..wellness.writer import inr

STEPS = [
    ("goals", "Set your goals", 7, "Week 1"),
    ("rd", "Start a recurring deposit", 21, "Week 3"),
    ("autopay", "Automate your bills", 60, "Month 2"),
    ("sip", "Begin a SIP", 90, "Month 3"),
    ("insurance", "Cover health and life", 150, "Month 5"),
    ("credit", "Build a credit record", 180, "Month 6"),
]
_RD = ("recurring deposit", " rd ", "rd inst", "rd-", "rd/")
_AUTO = ("nach", "autopay", "auto pay", "standing instruction", "si dr", "ecs", "mandate", "auto debit")


def _has(tx, words, debit=True):
    if tx is None or not len(tx):
        return False
    col = tx["narration"].astype(str).str.lower().map(lambda s: f" {s} ")
    mask = col.map(lambda s: any(w in s for w in words))
    if debit and "debit" in tx:
        mask &= tx["debit"] > 0
    return bool(mask.any())


def timeline(repo: Repo, uid: str, today: date | None = None) -> dict:
    today = today or date.today()
    ctx = load_context(repo, uid)
    if ctx is None:
        return {"steps": [], "done": 0, "total": len(STEPS), "anchor": None, "next": None}
    stmts = repo.list_statements(uid)
    anchor = min((datetime.fromisoformat(s["uploaded_at"]).date() for s in stmts if s.get("uploaded_at")), default=today)
    form, tx = ctx.form, ctx.tx
    invest = form.get("investments") or []
    pols = form.get("insurance") or []
    types = {p.get("type") for p in pols}
    m = compute_metrics(ctx)
    save = m.get("safe_to_save") or 0
    checks = {
        "goals": bool(repo.list_goals(uid) or form.get("goals")),
        "rd": any(i.get("instrument") == "rd" for i in invest) or _has(tx, _RD),
        "autopay": _has(tx, _AUTO),
        "sip": any(i.get("instrument") in ("sip", "mutual_fund") and (i.get("amount_monthly") or 0) > 0 for i in invest) or _has(tx, (" sip ", "sip-", "sip/")),
        "insurance": "health" in types and ("term_life" in types or not form.get("dependants")),
        "credit": any((l.get("emi") or 0) > 0 for l in (form.get("loans") or [])) or _has(tx, ("credit card", "cc payment", "cred ")),
    }
    hints = {
        "goals": "Write down what you are saving for and by when." + (f" You can safely set aside about {inr(save)} a month." if save > 0 else ""),
        "rd": f"A small recurring deposit of up to {inr(round(save * 0.5, -2))} a month builds the habit." if save >= 200 else
              "Free cash flow is too thin for a deposit right now. Fix the monthly gap first.",
        "autopay": "Put rent, power and phone bills on auto-debit so nothing is missed.",
        "sip": "Only after 3 months of emergency cover. Start small." if (m.get("ef_months") or 0) < 3 else "Your emergency cover allows a small SIP.",
        "insurance": "Health cover first. Add term life if anyone depends on you.",
        "credit": "Use a credit card or small loan lightly and repay on time to build a record.",
    }
    steps, nxt = [], None
    for key, title, days, when in STEPS:
        due = anchor + timedelta(days=days)
        done = checks[key]
        status = "done" if done else ("due" if today >= due else "upcoming")
        st = {"key": key, "title": title, "when": when, "due": due.isoformat(), "status": status, "hint": hints[key]}
        steps.append(st)
        if nxt is None and not done:
            nxt = st
    return {"steps": steps, "done": sum(s["status"] == "done" for s in steps), "total": len(steps), "anchor": anchor.isoformat(), "next": nxt}
