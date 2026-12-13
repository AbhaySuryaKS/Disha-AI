"""Agent 2: Financial Wellness batch graph (LangGraph), run after every statement upload:

      resolve_month -> review_last_plan -> monthly_check -> next_plan -> finalize

State holds only small JSON data; DataFrames are reloaded inside the nodes (so checkpointing works).
"""
from __future__ import annotations

import operator
from datetime import date
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph

from ..db import Repo
from .context import compute_metrics, health_score, load_context, next_month
from .planners import build_monthly_plan
from .review import review_month

AGENT = "wellness"


def latest_data_month(ctx) -> str | None:
    return str(ctx.tx["txn_date"].max().to_period("M")) if len(ctx.tx) else None


def plan_month_for(ctx) -> str:
    lm = latest_data_month(ctx)
    return next_month(lm) if lm else str(date.today().replace(day=1).isoformat())[:7]


# =================================================================================================
class BatchState(TypedDict, total=False):
    user_id: str
    month: str                      # optional: which month to review (default: latest month with data)
    run_month: str
    plan_month: str
    status: str                     # ok | no_profile | no_data
    review: dict
    metrics: dict
    health: dict
    next_plan: dict
    findings: list
    messages: Annotated[list, operator.add]
    result: dict


def build_wellness_batch_graph(repo: Repo, checkpointer=None):
    def resolve_month(state: BatchState):
        ctx = load_context(repo, state["user_id"])
        if ctx is None:
            return {"status": "no_profile", "messages": ["Complete onboarding first (Agent 1)."]}
        lm = state.get("month") or latest_data_month(ctx)
        if not lm:
            return {"status": "no_data", "messages": ["Upload a statement to run the monthly check."]}
        return {"status": "ok", "run_month": lm, "plan_month": next_month(lm)}

    def route(state: BatchState):
        return "review_last_plan" if state.get("status") == "ok" else END

    def review_last_plan(state: BatchState):
        ctx = load_context(repo, state["user_id"])
        return {"review": review_month(ctx, state["run_month"], persist=True)}

    def monthly_check(state: BatchState):
        ctx = load_context(repo, state["user_id"])
        m = compute_metrics(ctx)
        rv = state["review"]
        last = rv.get("score") if rv.get("status") in ("followed", "partial", "missed") else None
        if last is None:
            prior = [r for r in repo.list_reviews(state["user_id"]) if r["month"] < state["run_month"]]
            last = prior[-1]["score"] if prior else None
        h = health_score(m, last)
        findings = []
        if rv.get("status") in ("followed", "partial", "missed"):
            findings.append({"kind": f"plan_{rv['status']}", "text": rv["message"], "score": rv["score"], "streak": rv.get("streak", 0)})
        if m["ef_months"] is not None and m["ef_months"] < m["ef_target_months"]:
            findings.append({"kind": "emergency_fund", "text": f"Emergency fund covers {m['ef_months']:.1f} of {m['ef_target_months']} target months.",
                             "ef_months": m["ef_months"], "target": m["ef_target_months"]})
        if m["safe_to_save"] > 0:
            findings.append({"kind": "safe_to_save", "text": f"You can safely save about ₹{m['safe_to_save']:,.0f} next month.", "amount": m["safe_to_save"]})
        return {"metrics": m, "health": h, "findings": findings}

    def next_plan(state: BatchState):
        if state["review"].get("status") == "interim":
            return {"next_plan": None, "messages": ["Statement is partial; the next plan is created once the month is complete."]}
        ctx = load_context(repo, state["user_id"])
        m, uid, pm = state["metrics"], state["user_id"], state["plan_month"]
        rv, source, options = state["review"], "auto", None
        if rv.get("status") == "missed" and rv.get("options"):
            options = rv["options"]
            name = "realistic" if "realistic" in options else "gentler"
            plan, source = {**options[name]["plan"], "month": pm}, f"replan_default_{name}"
        else:
            rp = repo.get_latest_plan(uid, "recovery", "active")
            if rp and rp["result"].get("remaining", 0) > 0:
                acc = rp["result"].get("accepted_option") or {}
                rec = min(acc.get("monthly_recovery", 0.0), rp["result"]["remaining"])
                plan = build_monthly_plan(m, pm, recovery_target=rec, cut_pct=acc.get("cut_pct", 0.0),
                                          sip_target=0.0 if acc.get("sip_paused") else None)
                source = "recovery_active"
            else:
                plan = build_monthly_plan(m, pm)
        pid = repo.add_monthly_plan(uid, pm, plan, source)
        saved = repo.get_active_monthly_plan(uid, pm)
        repo.audit(uid, AGENT, "monthly_plan_saved", {"month": pm, "source": source})
        return {"next_plan": {"id": pid, "source": source, "plan": saved["plan"], "options": options}}

    def finalize(state: BatchState):
        return {"result": {"run_month": state["run_month"], "plan_month": state["plan_month"], "metrics": state["metrics"],
                           "health": state["health"], "review": state["review"], "next_plan": state.get("next_plan"),
                           "findings": state["findings"]}}

    g = StateGraph(BatchState)
    for name, fn in [("resolve_month", resolve_month), ("review_last_plan", review_last_plan), ("monthly_check", monthly_check),
                     ("next_plan", next_plan), ("finalize", finalize)]:
        g.add_node(name, fn)
    g.add_edge(START, "resolve_month")
    g.add_conditional_edges("resolve_month", route, ["review_last_plan", END])
    g.add_edge("review_last_plan", "monthly_check")
    g.add_edge("monthly_check", "next_plan")
    g.add_edge("next_plan", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)
