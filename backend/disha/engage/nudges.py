"""Agent 5, part 1: decides what is worth telling the user today. Every rule is a plain function; every nudge has
a dedupe key, so running the job twice (or every day) never repeats a message."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd

from ..db import Repo
from ..narrator import narrate
from ..wellness.context import compute_metrics, health_score, load_context
from ..wellness.writer import inr

ENGAGE_KINDS = {"statement_due", "review_result", "streak", "ef_milestone", "pace_warning", "recovery_progress", "goal_deadline",
                "alert_reminder", "event_reminder", "insurance_gap", "digest"}
STREAKS = (3, 6, 12)
EF_STEPS = (25, 50, 75, 100)


def _n(kind, title, body, key, priority=2, payload=None):
    return {"kind": kind, "title": title, "body": body, "dedupe_key": key, "priority": priority, "payload": payload or {}}


def _age_days(iso: str, today: date) -> int:
    return (today - datetime.fromisoformat(iso).date()).days


def generate(repo: Repo, uid: str, today: date) -> list[dict]:
    ctx = load_context(repo, uid)
    if ctx is None:
        return []
    m = compute_metrics(ctx)
    out: list[dict] = []
    this_month, prev_month = today.strftime("%Y-%m"), str((pd.Period(today.strftime("%Y-%m"), "M") - 1))
    last_data = str(ctx.tx["txn_date"].max().to_period("M")) if len(ctx.tx) else None

    # 1. statement due
    if last_data and today.day >= 3 and last_data < prev_month:
        out.append(_n("statement_due", f"Upload your {prev_month} statement",
                      f"Send me your {prev_month} statement so I can check last month's plan and prepare this month's.", f"stmt:{prev_month}", 2))

    # 2. review result (+ 3. streak)
    reviews = repo.list_reviews(uid)
    if reviews:
        rv = reviews[-1]
        if rv["status"] in ("followed", "partial", "missed"):
            title = {"followed": "You followed your plan. Well done!", "partial": "You mostly followed your plan",
                     "missed": "Last month's plan was missed"}[rv["status"]]
            body = rv["message"] + (" Open the app to choose how we fix the next months." if rv["status"] == "missed" and not rv.get("accepted_option") else "")
            out.append(_n("review_result", title, body, f"review:{rv['id']}", 1 if rv["status"] == "missed" and not rv.get("accepted_option") else 2,
                          {"review_id": rv["id"], "status": rv["status"]}))
        for s in STREAKS:
            if (rv.get("streak") or 0) >= s and rv["status"] == "followed":
                out.append(_n("streak", f"{s} months in a row on plan", f"You have followed your plan {s} months running. That habit is what builds wealth.",
                              f"streak:{s}", 3, {"streak": s}))
    # 4. emergency fund milestones
    if m["ef_target_amount"]:
        pct = int(m["emergency_fund"] / m["ef_target_amount"] * 100)
        hit = [s for s in EF_STEPS if pct >= s]
        if hit:
            s = max(hit)
            out.append(_n("ef_milestone", f"Emergency fund {s}% complete" if s < 100 else "Emergency fund complete",
                          f"Your emergency fund is {inr(m['emergency_fund'])}, {s}% of your {inr(m['ef_target_amount'])} target."
                          + (" You are now covered for the months you planned." if s == 100 else ""), f"ef:{s}", 3, {"pct": pct}))
    # 5. mid-month pace on flexible limits
    plan = repo.get_active_monthly_plan(uid, this_month)
    if plan and today.day <= 25:
        t = ctx.tx[(ctx.tx["txn_date"].dt.strftime("%Y-%m") == this_month) & (ctx.tx["debit"] > 0)]
        if len(t):
            spent = t.groupby("category")["debit"].sum()
            for cat, limit in plan["plan"].get("limits", {}).items():
                used = float(spent.get(cat, 0.0))
                if limit and used / limit >= 0.8:
                    out.append(_n("pace_warning", f"{cat.replace('_', ' ').title()} limit almost used",
                                  f"You have spent {inr(used)} of your {inr(limit)} {cat.replace('_', ' ')} limit for {this_month}, and the month is not over.",
                                  f"pace:{this_month}:{cat}", 2, {"category": cat}))
    # 6. recovery progress
    rec = repo.get_latest_plan(uid, "recovery", "active")
    if rec and rec["result"].get("remaining") is not None:
        r = rec["result"]
        done = r["uncovered"] - r["remaining"]
        out.append(_n("recovery_progress", "Recovery plan update",
                      f"You have recovered {inr(done)} of {inr(r['uncovered'])}." + (" It is complete." if r["remaining"] <= 0 else f" {inr(r['remaining'])} to go."),
                      f"rec:{rec['id']}:{int(r['remaining'])}", 3))
    # 7. goal deadlines
    for g in repo.list_goals(uid):
        if g["target_date"] and 0 <= (date.fromisoformat(g["target_date"]) - today).days <= 60 and (g["saved_amount"] or 0) < g["target_amount"]:
            out.append(_n("goal_deadline", f"Goal '{g['name']}' is close",
                          f"'{g['name']}' ({inr(g['target_amount'])}) is due on {g['target_date']}. Check whether you are on track.",
                          f"goal:{g['id']}:{this_month}", 2, {"goal_id": g["id"]}))
    # 8. unanswered fraud alerts, 9. unanswered life events
    for a in repo.list_fraud_alerts(uid, "open"):
        if a["severity"] in ("high", "medium") and _age_days(a["created_at"], today) >= 2:
            out.append(_n("alert_reminder", "Still waiting: was this payment you?", f"{a['detail']['date']}: {a['detail']['narration']}. Please confirm.",
                          f"alertrem:{a['id']}", 1, {"alert_id": a["id"]}))
    for e in repo.get_events(uid, status="proposed"):
        if _age_days(e["created_at"], today) >= 2:
            out.append(_n("event_reminder", "Did this really happen?", f"{e['note']} Confirm or dismiss it so your plan stays right.",
                          f"evrem:{e['id']}", 2, {"event_id": e["id"]}))
    # 10. insurance gaps, once a quarter
    if m["insurance_gaps"]:
        q = f"{today.year}-Q{(today.month - 1) // 3 + 1}"
        out.append(_n("insurance_gap", "Insurance gap", "Your cover has gaps: " + "; ".join(m["insurance_gaps"]) + ".", f"ins:{q}", 3))
    # 11. monthly digest (for the previous month)
    prev_rv = next((r for r in reviews if r["month"] == prev_month), None)
    if prev_rv and today.day >= 1:
        h = health_score(m, prev_rv["score"])
        out.append(_n("digest", f"Your {prev_month} summary",
                      f"Health score {h['total']} out of 100. Plan adherence {prev_rv['score']:.0f}. You can safely save about {inr(m['safe_to_save'])} a month. "
                      f"Emergency fund covers {m['ef_months'] or 0:.1f} of {m['ef_target_months']} months.", f"digest:{prev_month}", 2, {"health": h}))
    for n in out:
        n["body"] = narrate(repo, uid, "nudge", {"kind": n["kind"], "title": n["title"], "facts": n["body"], "payload": n["payload"]},
                            "Write the body of a short notification to the person. Lead with what matters, stay accurate to the facts, and give one clear next step. No greeting.",
                            n["body"], max_words=45)
    return out


def apply_caps(repo: Repo, uid: str, nudges: list[dict], today: date) -> list[dict]:
    """Respects the user's settings: nudges can be switched off, and at most N a week (priority-1 items always get through)."""
    prefs = repo.get_settings(uid)
    fresh = [n for n in nudges if not any(x["dedupe_key"] == n["dedupe_key"] for x in repo.list_notifications(uid, limit=500))]
    if not prefs["nudges"]:
        return [n for n in fresh if n["priority"] == 1]
    since = today - timedelta(days=7)
    recent = [x for x in repo.list_notifications(uid, limit=100) if x["kind"] in ENGAGE_KINDS and datetime.fromisoformat(x["created_at"]).date() > since]
    slots = max(0, prefs["max_per_week"] - len(recent))
    fresh.sort(key=lambda n: n["priority"])
    keep = [n for n in fresh if n["priority"] == 1]
    keep += [n for n in fresh if n["priority"] > 1][:slots]
    return keep
