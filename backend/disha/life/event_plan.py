"""Life-event planner for anything the user describes, in the past or the future. Pure maths on the user's own numbers."""
from __future__ import annotations

import math
from datetime import date

from .. import config
from ..wellness.context import apply_salary_rules, ceil100, floor100
from ..wellness.planners import build_monthly_plan

MAX_FLEX_CUT = 0.5


def _months_between(d1: date, d2: date) -> int:
    return (d2.year - d1.year) * 12 + d2.month - d1.month


def plan_life_event(m: dict, a: dict, today: date, start_month: str) -> dict:
    title = (a.get("title") or "this event").strip()[:60]
    timing = a.get("timing") or "future"
    cost = max(0.0, float(a.get("one_time_cost") or 0))
    paid = max(0.0, float(a.get("already_paid") or 0))
    paid_from = a.get("paid_from") or "none"
    d_cost = float(a.get("monthly_cost_change") or 0)
    d_income = float(a.get("income_change_monthly") or 0)
    ev_date = None
    if a.get("event_date"):
        try:
            ev_date = date.fromisoformat(a["event_date"])
        except ValueError:
            ev_date = None
    if timing == "future" and cost > 0 and ev_date is None:
        return {"needs": "event_date", "question": "When is it happening, roughly? A month and year is enough."}
    if timing == "future" and ev_date and ev_date <= today:
        timing = "past"

    income = m["income"] + d_income
    fixed = max(0.0, m["fixed_total"] + d_cost)
    emi, sip = m["emi_total"], m["invest_monthly"]
    committed = fixed + emi
    base_limits = {c: ceil100(v) for c, v in m["flex_by_cat"].items() if v > 0}
    limits0, capacity = apply_salary_rules(income, fixed, emi, sip, dict(base_limits))
    flex_total = sum(limits0.values())
    save_cap = max(0.0, floor100(config.SAFE_SAVE_SHARE * capacity))
    liquid = m.get("liquid") if m.get("liquid") is not None else m["emergency_fund"]
    floor_cash = 3 * committed
    usable_now = max(0.0, (liquid or 0) - floor_cash)

    if timing == "future":
        need = cost
        months = max(1, _months_between(today, ev_date))
        goal_date = ev_date.isoformat()
    else:
        need = paid if paid_from != "none" else max(paid, cost)
        months = 6
        goal_date = None

    deficit_after_change = max(0.0, -capacity)
    monthly_needed = ceil100(need / months) if need else 0.0
    cut_room = MAX_FLEX_CUT * flex_total
    cut_needed = max(0.0, monthly_needed - save_cap)
    feasible = deficit_after_change == 0 and cut_needed <= cut_room
    pct = 0.0
    if cut_needed and flex_total:
        pct = min(MAX_FLEX_CUT, math.ceil(cut_needed / flex_total * 20) / 20)

    stretch = None
    if not feasible and need:
        shortfall_total = max(0.0, need - (save_cap + cut_room) * months)
        use_buffer = min(usable_now, shortfall_total)
        stretch = {"from_cash_cushion": round(use_buffer), "still_short": round(max(0.0, shortfall_total - use_buffer))}
    options = []
    if not feasible and need and (save_cap + cut_room) > 0:
        options.append({"kind": "delay", "months": math.ceil(need / (save_cap + cut_room)),
                        "text": "Give it more time at the maximum comfortable saving."})
    if not feasible and need:
        options.append({"kind": "spend_less", "affordable_amount": floor100((save_cap + cut_room) * months + (stretch or {}).get("from_cash_cushion", 0)),
                        "text": "Keep the cost within what your plan can carry."})

    plan_m = {**m, "income": income, "fixed_total": fixed}
    if feasible or deficit_after_change:
        chosen_pct = pct if feasible else MAX_FLEX_CUT
        proposal = build_monthly_plan(plan_m, start_month, recovery_target=monthly_needed if feasible else 0.0, cut_pct=chosen_pct,
                                      sip_target=0.0 if deficit_after_change > 0 else None)
    else:
        proposal = build_monthly_plan(plan_m, start_month, recovery_target=min(monthly_needed, save_cap), cut_pct=MAX_FLEX_CUT)

    changes = {"monthly_plan": True}
    if need and timing == "future":
        changes["goal"] = {"name": title, "target": round(need), "deadline": goal_date}
    if d_cost > 0:
        changes["monthly_cost"] = {"label": title, "amount": round(d_cost)}
    if d_income:
        changes["salary"] = round(income)
    if proposal["sip_target"] == 0 and sip:
        changes["sip_paused"] = True

    return {
        "type": "life_plan", "title": title, "timing": timing, "decision": "plan" if feasible else ("stretch" if stretch and not stretch["still_short"] else "not_feasible"),
        "numbers": {"amount_to_cover": round(need), "months": months, "monthly_needed": monthly_needed, "monthly_saving_capacity": save_cap,
                    "flex_cut_pct": pct if feasible else None, "flex_cut_room": round(cut_room), "cash_cushion_usable": round(usable_now),
                    "liquid_now": None if liquid is None else round(liquid), "keep_floor": round(floor_cash),
                    "income_after": round(income), "fixed_after": round(fixed), "deficit_each_month": round(deficit_after_change),
                    "paid_from": paid_from if timing == "past" else None},
        "stretch": stretch, "options": options, "changes": changes, "monthly_plan_proposal": proposal,
    }
