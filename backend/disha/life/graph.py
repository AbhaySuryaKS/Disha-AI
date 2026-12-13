"""Agent 4: Life Event, built with LangGraph.  Two graphs:

1. DETECT graph (after each statement upload):
      load -> detect -> store_proposed -> notify -> finalize

2. RESPOND graph (user declares, confirms or dismisses an event; also used by "Ask the CA"):
      route -> declare | confirm | dismiss -> writer
   Follow-ups reuse the Wellness planners: hike plan, recovery plan, plus lean-budget, income-drop and goal plans.
"""
from __future__ import annotations

from datetime import date
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..db import Repo
from ..narrator import narrate
from ..wellness.context import compute_metrics, load_context
from ..wellness.graph import plan_month_for
from ..wellness.planners import emergency_recovery_plan, salary_hike_plan
from ..wellness.writer import DISCLAIMER, RENDERERS, render
from . import plans as P
from . import text as T
from .detect import detect_events

AGENT = "life"
SPEND_TYPES = {"emergency", "large_expense", "education_fee", "wedding_spend", "big_trip", "big_purchase"}
LABEL = {"salary_up": "a salary increase", "salary_down": "a salary decrease", "income_gap": "a missing salary credit",
         "emergency": "an emergency expense", "large_expense": "a large one-off expense", "education_fee": "an education fee",
         "wedding_spend": "wedding spending", "big_trip": "a big trip", "big_purchase": "a big purchase", "new_loan": "a new loan EMI"}


class DetectState(TypedDict, total=False):
    user_id: str
    found: list
    new_events: list
    result: dict


def build_life_detect_graph(repo: Repo):
    def load_and_detect(state: DetectState):
        tx = repo.get_transactions(state["user_id"])
        form = repo.get_form(state["user_id"]) or {}
        return {"found": detect_events(tx, float(form.get("monthly_salary") or 0))}

    def store(state: DetectState):
        new = []
        for e in state["found"]:
            key = e["dedupe_key"]
            existing = [x for x in repo.get_events(state["user_id"], status=None) if x["dedupe_key"] == key]
            if existing:
                continue
            eid = repo.add_event(state["user_id"], e["type"], e["event_date"], e["amount"], e["category"], e["note"],
                                 status="proposed", source="detected", detail=e["detail"], dedupe_key=key)
            new.append({**e, "id": eid})
        return {"new_events": new}

    def notify(state: DetectState):
        for e in state["new_events"]:
            repo.add_notification(state["user_id"], "life_event", f"Did this happen: {LABEL.get(e['type'], e['type'])}?",
                                  f"{e['note']} Tell me if it is real and I will update your plan.", {"event_id": e["id"]},
                                  dedupe_key=f"event:{e['id']}")
        return {}

    def finalize(state: DetectState):
        pend = repo.get_events(state["user_id"], status="proposed")
        return {"result": {"type": "life_events_detected", "new": len(state["new_events"]), "pending": pend}}

    g = StateGraph(DetectState)
    for n, f in [("load_detect", load_and_detect), ("store_proposed", store), ("notify", notify), ("finalize", finalize)]:
        g.add_node(n, f)
    g.add_edge(START, "load_detect"); g.add_edge("load_detect", "store_proposed")
    g.add_edge("store_proposed", "notify"); g.add_edge("notify", "finalize"); g.add_edge("finalize", END)
    return g.compile()


# =================================================================================================
class RespondState(TypedDict, total=False):
    user_id: str
    mode: str                    # declare | confirm | dismiss
    message: str
    today: str                   # ISO date, optional (tests)
    event_id: int
    answers: dict                # {amount, months, new_rent, new_salary, option, funded_from}
    result: dict
    plan_id: int
    answer: str


def build_life_respond_graph(repo: Repo, llm=None):
    def _ctx(uid):
        c = load_context(repo, uid)
        if c is None:
            raise ValueError("Complete onboarding first.")
        return c

    def needs(field, event_id=None, kind=None):
        return {"result": {"type": "life_event", "kind": kind, "needs": {"field": field, "question": T.QUESTIONS.get(field, field)}, "event_id": event_id}}

    def route(state: RespondState):
        return {}

    def go(state: RespondState):
        return state.get("mode", "declare")

    # ---- declare -------------------------------------------------------------------------------
    def declare(state: RespondState):
        uid, answers = state["user_id"], dict(state.get("answers") or {})
        today = date.fromisoformat(state["today"]) if state.get("today") else date.today()
        pending = [e for e in repo.get_events(uid, status="needs_info")]
        ex = T.extract(state.get("message", ""), today)
        if pending and not ex["kind"]:                       # the user is answering our last question
            ev = pending[-1]
            field = ev["detail"].get("asked")
            val = ex["amount"]
            if field == "goal":
                amt, mon = ex["amount"] or ev["detail"].get("amount"), ex["months"] or ev["detail"].get("months")
                if amt is None or mon is None:
                    return needs("goal", ev["id"], ev["type"])
                answers.update(amount=amt, months=mon)
            elif field in ("new_rent", "new_salary") and val is not None:
                answers[field] = val
            else:
                return needs(field or "goal", ev["id"], ev["type"])
            return {"event_id": ev["id"], "answers": answers, "mode": "confirm", "result": {"resume": True}}
        kind = ex["kind"]
        if kind is None:
            return {"result": {"type": "info", "text": "I could not tell which life event you mean. You can tell me about a job change, pay cut, wedding, baby, house, studies or a move."}}
        detail = {"text": ex["text"], "amount": ex["amount"], "months": ex["months"]}
        if kind in T.GOAL_TYPES and (ex["amount"] is None or ex["months"] is None):
            detail["asked"] = "goal"
            eid = repo.add_event(uid, kind, today.isoformat(), 0.0, "", ex["text"], status="needs_info", source="user", detail=detail)
            return {**needs("goal", eid, kind), "event_id": eid}
        if kind == "relocation" and not answers.get("new_rent"):
            detail["asked"] = "new_rent"
            eid = repo.add_event(uid, kind, today.isoformat(), 0.0, "", ex["text"], status="needs_info", source="user", detail=detail)
            return {**needs("new_rent", eid, kind), "event_id": eid}
        if kind == "salary_down" and ex["amount"] is None:
            detail["asked"] = "new_salary"
            eid = repo.add_event(uid, kind, today.isoformat(), 0.0, "", ex["text"], status="needs_info", source="user", detail=detail)
            return {**needs("new_salary", eid, kind), "event_id": eid}
        if kind == "salary_down":
            answers["new_salary"] = ex["amount"]
        if kind in T.GOAL_TYPES:
            answers.update(amount=ex["amount"], months=ex["months"])
        eid = repo.add_event(uid, kind, today.isoformat(), ex["amount"] or 0.0, "", ex["text"], status="proposed", source="user", detail=detail)
        return {"event_id": eid, "answers": answers, "mode": "confirm"}

    def after_declare(state: RespondState):
        r = state.get("result") or {}
        return "writer" if (r.get("needs") or r.get("type") == "info") else "confirm"

    # ---- confirm -> plan -----------------------------------------------------------------------
    def confirm(state: RespondState):
        uid, a = state["user_id"], dict(state.get("answers") or {})
        ev = repo.get_event(state["event_id"])
        if not ev or ev["user_id"] != uid:
            raise ValueError("Unknown event.")
        if ev["status"] in ("dismissed", "done"):
            raise ValueError("This event was already handled.")
        ctx = _ctx(uid)
        m = compute_metrics(ctx)
        month, t, res = plan_month_for(ctx), ev["type"], None
        ptype = None

        if t == "salary_up":
            new = ev["detail"].get("new") or ev["amount"]
            res = salary_hike_plan(m, new, month)
            if res["decision"] == "plan":
                repo.update_salary(uid, new, ev["event_date"], "detected")
            ptype = "hike"
        elif t in SPEND_TYPES:
            res = emergency_recovery_plan(m, ev["amount"], month, a.get("funded_from", "savings"), a.get("insured_covered", 0.0))
            ptype = "recovery"
        elif t == "income_gap":
            opt = a.get("option")
            if opt not in ("job_loss", "delayed", "other"):
                return {"result": {"type": "life_event", "kind": "income_gap", "event_id": ev["id"],
                                   "needs": {"field": "option", "question": "What happened?", "options": ["job_loss", "delayed", "other"]}}}
            if opt == "job_loss":
                res, ptype = P.job_loss_plan(m, month), "job_loss"
            else:
                repo.set_event_status(ev["id"], "dismissed")
                return {"result": {"type": "life_event", "kind": "income_gap", "actions": [
                    "Thanks. I will keep watching your salary credits and update the plan once the next one arrives."]}}
        elif t == "job_loss":
            res, ptype = P.job_loss_plan(m, month), "job_loss"
        elif t == "salary_down":
            new = a.get("new_salary") or ev["detail"].get("new")
            if not new:
                return needs("new_salary", ev["id"], t)
            res = P.income_drop_plan(m, compute_metrics(ctx, income_override=new), month)
            repo.update_salary(uid, new, ev["event_date"], "user")
            ptype = "income_drop"
        elif t in T.GOAL_TYPES:
            amt, months = a.get("amount") or ev["detail"].get("amount"), a.get("months") or ev["detail"].get("months")
            if not amt or not months:
                return needs("goal", ev["id"], t)
            res, ptype = P.goal_event_plan(m, t, amt, months), "goal_event"
        elif t == "relocation":
            nr = a.get("new_rent") or ev["detail"].get("new_rent")
            if not nr:
                return needs("new_rent", ev["id"], t)
            res, ptype = P.relocation_plan(m, nr), "relocation"
        elif t == "new_loan":
            declared = sum(l.get("emi", 0) for l in ctx.form.get("loans", []))
            res, ptype = P.new_loan_check(m, ev["amount"], declared), "new_loan"
        else:
            raise ValueError(f"Unsupported event type {t}")

        repo.set_event_status(ev["id"], "confirmed")
        wrapped = res if res.get("type") == "life_event" else {"type": "life_event", "kind": t, "plan": res}
        wrapped["event_id"] = ev["id"]
        wrapped["summary"] = narrate(repo, uid, "life", {"event": {"type": t, "amount": ev["amount"], "date": ev["event_date"], "note": ev["note"]}, "plan": res},
                                     "Explain what this life event does to the person's finances and the plan you are proposing. Be honest if it strains their budget or emergency fund, and say what you recommend they change.",
                                     "", max_words=110)
        pid = repo.add_plan(uid, ptype, {"event_id": ev["id"], **a}, res)
        repo.audit(uid, AGENT, "event_confirmed", {"event_id": ev["id"], "type": t, "plan_id": pid})
        return {"result": wrapped, "plan_id": pid}

    def dismiss(state: RespondState):
        ev = repo.get_event(state["event_id"])
        if not ev or ev["user_id"] != state["user_id"]:
            raise ValueError("Unknown event.")
        repo.set_event_status(ev["id"], "dismissed")
        repo.audit(state["user_id"], AGENT, "event_dismissed", {"event_id": ev["id"]})
        return {"result": {"type": "life_event", "kind": "dismissed", "actions": ["Okay, I will not change your plan for that."]}}

    def writer(state: RespondState):
        r = state["result"]
        return {"answer": r["text"] if r.get("type") == "info" else f"{render(r)}\n\n{DISCLAIMER}"}

    g = StateGraph(RespondState)
    for n, f in [("route", route), ("declare", declare), ("confirm", confirm), ("dismiss", dismiss), ("writer", writer)]:
        g.add_node(n, f)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", go, {"declare": "declare", "confirm": "confirm", "dismiss": "dismiss"})
    g.add_conditional_edges("declare", after_declare, {"writer": "writer", "confirm": "confirm"})
    g.add_edge("confirm", "writer"); g.add_edge("dismiss", "writer"); g.add_edge("writer", END)
    return g.compile()


# renderer -------------------------------------------------------------------------------------------
from ..wellness.writer import inr  # noqa: E402


def render_life(p: dict) -> str:
    k, n = p.get("kind"), p.get("numbers", {})
    if p.get("needs"):
        q = p["needs"]["question"]
        return q + (" Reply with one of: " + ", ".join(p["needs"]["options"]) + "." if p["needs"].get("options") else "")
    if "plan" in p and k in ("salary_up", *SPEND_TYPES):
        return render(p["plan"])
    if k == "job_loss":
        s = (f"I am sorry, that is a hard thing to go through. On a lean budget you need about {inr(n['lean_monthly'])} a month. "
             f"Your emergency fund of {inr(n['emergency_fund'])} covers about {n['runway_months']} months")
        if n["runway_months_with_balance"] is not None and n["runway_months_with_balance"] != n["runway_months"]:
            s += f" (about {n['runway_months_with_balance']} months if your bank balance is separate from it)"
        s += f". Status: {p['status']}."
    elif k == "income_drop":
        s = (f"Your income drops by {inr(n['drop'])} a month, from {inr(n['old_income'])} to {inr(n['new_income'])}. "
             f"What you can safely save goes from {inr(n['old_safe_to_save'])} to {inr(n['new_safe_to_save'])}.")
    elif k == "goal":
        nm = {"marriage": "your wedding", "baby": "the baby", "house": "your home", "education": "your studies"}.get(p["name"], p["name"])
        s = (f"For {nm}: {inr(n['target'])} in {n['months']} months needs {inr(n['monthly_needed'])} a month. "
             f"You can set aside about {inr(n['monthly_capacity'])} a month safely, so this is {'doable' if n['feasible'] else 'not doable on that timeline'}.")
        if not n["feasible"]:
            s += f" Either allow {n.get('months_needed')} months or aim for about {inr(n.get('affordable_target', 0))} in the time you have."
        if p["name"] == "house":
            s += f" Keep any new EMI under {inr(n['max_new_emi'])} a month to stay within the 40% limit."
    elif k == "relocation":
        s = (f"Rent changes from {inr(n['old_rent'])} to {inr(n['new_rent'])} ({'+' if n['rent_change'] >= 0 else '-'}{inr(abs(n['rent_change']))}). "
             f"What you can safely save becomes about {inr(n['new_safe_to_save'])} a month.")
    elif k == "new_loan":
        s = (f"A new EMI of {inr(n['new_emi']):s} takes your total EMIs to about {inr(n['emi_total_after'])} a month, "
             f"{n['emi_ratio_after']:.0%} of income (limit {n['limit']:.0%}): {'within the limit' if n['within_limit'] else 'above the limit'}.")
    elif k == "dismissed":
        s = ""
    else:
        s = "Noted."
    acts = p.get("actions") or []
    return (s + ("\n\nNext steps:\n" + "\n".join(f"- {a}" for a in acts) if acts else "")).strip()


RENDERERS["life_event"] = render_life
RENDERERS["life_events_detected"] = lambda p: (
    f"I noticed {len(p['pending'])} thing(s) that might be life events. Please confirm or dismiss each one." if p["pending"]
    else "I did not find any new life events.")
