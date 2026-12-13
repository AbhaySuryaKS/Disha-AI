"""Agent 4, part 3: what to do about each life event. Numbers only; wording is in render.py.
Reuses the Wellness planners, so the monthly-plan maths stays in one place."""
from __future__ import annotations

import math

from .. import config
from ..wellness.context import ceil100, floor100
from ..wellness.planners import build_monthly_plan


def job_loss_plan(m: dict, month: str) -> dict:
    """Lean budget and runway after losing income. Pauses SIP, trims flexible spending, protects cover."""
    lean_limits = {c: ceil100(v * (0.5 if c == "travel" else 0.0)) for c, v in m["flex_by_cat"].items() if v > 0}
    lean_limits = {c: v for c, v in lean_limits.items() if v > 0}
    lean = m["fixed_total"] + m["emi_total"] + sum(lean_limits.values())
    ef, bal = m["emergency_fund"], m["latest_balance"] or 0.0
    runway = round(ef / lean, 1) if lean else None
    runway_bal = round((ef + bal) / lean, 1) if lean else None
    status = "healthy" if (runway or 0) >= 6 else "tight" if (runway or 0) >= 3 else "urgent"
    proposal = build_monthly_plan({**m, "income": 0.0}, month, limits=lean_limits, sip_target=0.0)
    proposal["savings_target"] = 0.0
    actions = ["Pause your SIP and any new investments until income returns (units you already own can stay).",
               "Keep health and term insurance premiums paid: a lapse costs far more than the premium.",
               "Tell your lender early if an EMI will be hard; ask about a short moratorium or restructuring before you miss one.",
               "Check what is due from your employer (notice-period pay, leave encashment, PF) and what your EPF rules allow.",
               "Do not take instant-loan apps or credit-card cash advances to cover bills."]
    return {"type": "life_event", "kind": "job_loss", "status": status,
            "numbers": {"lean_monthly": round(lean, 2), "runway_months": runway, "runway_months_with_balance": runway_bal,
                        "emergency_fund": ef, "normal_monthly_commitments": m["committed"]},
            "lean_limits": lean_limits, "actions": actions, "monthly_plan_proposal": proposal}


def income_drop_plan(m_old: dict, m_new: dict, month: str) -> dict:
    deficit = max(0.0, -m_new["free_cash_flow"])
    flex = m_new["flexible_avg"]
    cut = 0.0 if not deficit or not flex else min(0.5, math.ceil(deficit / flex * 20) / 20)
    flex_after = flex * (1 - cut)
    sip_paused = m_new["income"] - m_new["fixed_total"] - m_new["emi_total"] - m_new["invest_monthly"] - flex_after < 0
    proposal = build_monthly_plan(m_new, month, cut_pct=cut, sip_target=0.0 if sip_paused else None)
    return {"type": "life_event", "kind": "income_drop",
            "numbers": {"old_income": m_old["income"], "new_income": m_new["income"], "drop": round(m_old["income"] - m_new["income"], 2),
                        "old_safe_to_save": m_old["safe_to_save"], "new_safe_to_save": m_new["safe_to_save"],
                        "flex_cut_pct": cut, "sip_paused": sip_paused},
            "actions": ([f"Trim flexible spending by {cut:.0%}."] if cut else []) + (["Pause the SIP until things improve."] if sip_paused else []) +
                       ["Fixed bills and EMIs stay as they are."], "monthly_plan_proposal": proposal}


def goal_event_plan(m: dict, name: str, amount: float, months: int, saved: float = 0.0) -> dict:
    """Can the user reach `amount` in `months` months from what is safe to save?"""
    months = max(1, int(months))
    need = max(0.0, amount - saved)
    ef_first = (m.get("cover_months") if m.get("cover_months") is not None else (m["ef_months"] or 0) or 0) < config.EF_MIN_MONTHS
    capacity = floor100(m["safe_to_save"] * (0.5 if ef_first else 1.0))
    monthly = math.ceil(need / months / 100) * 100
    feasible = monthly <= capacity
    out = {"type": "life_event", "kind": "goal", "name": name,
           "numbers": {"target": amount, "months": months, "monthly_needed": monthly, "monthly_capacity": capacity,
                       "safe_to_save": m["safe_to_save"], "ef_first": ef_first, "feasible": feasible,
                       "max_new_emi": floor100(max(0.0, config.EMI_RATIO_LIMIT * m["income"] - m["emi_total"]))},
           "actions": []}
    if not feasible:
        out["numbers"]["months_needed"] = math.ceil(need / capacity) if capacity else None
        out["numbers"]["affordable_target"] = floor100(capacity * months + saved)
    if ef_first:
        out["actions"].append("Your emergency fund is below 3 months of expenses, so only half of what you can safely save goes to this goal until it is rebuilt.")
    if name == "house":
        out["actions"].append("Keep all EMIs together under 40% of income, including the new home loan.")
    if name == "baby":
        out["actions"].append("Check that your health insurance covers maternity and when the waiting period ends.")
    if name == "marriage":
        out["actions"].append("Decide the budget first; borrowing for a wedding is the most common way people end up with a high-interest loan.")
    return out


def relocation_plan(m: dict, new_rent: float) -> dict:
    old = m["fixed_by_cat"].get("rent", 0.0)
    delta = new_rent - old
    return {"type": "life_event", "kind": "relocation",
            "numbers": {"old_rent": old, "new_rent": new_rent, "rent_change": delta, "old_safe_to_save": m["safe_to_save"],
                        "new_safe_to_save": floor100(max(0.0, m["safe_to_save"] - config.SAFE_SAVE_SHARE * delta))},
            "actions": ["Add the security deposit and moving costs as a goal; ask the landlord how many months of deposit are needed.",
                        "Update your rent and salary (if it changes) in your profile so the plan uses the new numbers."]}


def new_loan_check(m: dict, emi: float, declared_emis: float) -> dict:
    after = max(m["emi_total"], declared_emis + emi)
    ratio = after / m["income"] if m["income"] else 0.0
    ok = ratio <= config.EMI_RATIO_LIMIT
    return {"type": "life_event", "kind": "new_loan",
            "numbers": {"new_emi": emi, "emi_total_after": round(after, 2), "emi_ratio_after": round(ratio, 3),
                        "limit": config.EMI_RATIO_LIMIT, "within_limit": ok},
            "actions": [] if ok else ["Do not take any further EMI until the total is back under 40% of income.",
                                      "If this loan is expensive, prepaying it is usually a better use of spare money than a new SIP."]}
