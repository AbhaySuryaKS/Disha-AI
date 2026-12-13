"""The Wellness planners. Every function takes already-computed metrics and returns a plain dict.

hike | recovery | invest | purchase | new-earner | monthly plan.  Numbers only; wording is done later.
"""
from __future__ import annotations

import math
from datetime import date

from .. import config
from .context import apply_salary_rules, cover_of, ceil100, floor100, next_month, r100
from .curated import platforms_for


# ----------------------------------------------------------------------------------------------
# monthly plan (the yardstick used by the monthly plan review)
# ----------------------------------------------------------------------------------------------
def build_monthly_plan(m: dict, month: str, recovery_target: float = 0.0, cut_pct: float = 0.0,
                       savings_factor: float = 1.0, sip_target: float | None = None,
                       limits: dict | None = None, extra_savings: float = 0.0) -> dict:
    limits = limits if limits is not None else {c: ceil100(v * (1 - cut_pct)) for c, v in m["flex_by_cat"].items() if v > 0}
    sip = m["invest_monthly"] if sip_target is None else sip_target
    limits, capacity = apply_salary_rules(m["income"], m["fixed_total"], m["emi_total"], sip, limits)
    flex_total = sum(limits.values())
    ef_min = floor100(config.EF_MONTHLY_SHARE * m["income"])
    recovery = floor100(min(recovery_target, max(0.0, capacity)))
    free_saving = floor100(max(0.0, config.SAFE_SAVE_SHARE * savings_factor * (capacity - recovery))) + extra_savings
    free_saving = max(free_saving, min(ef_min, floor100(max(0.0, capacity - recovery))))
    return {
        "month": month, "income_expected": m["income"], "limits": limits, "flex_total": flex_total,
        "fixed": {**m["fixed_by_cat"], **({"loan_emi": m["emi_total"]} if m["emi_total"] else {})},
        "sip_target": round(sip, 2), "savings_target": free_saving, "recovery_target": recovery,
        "savings_purpose": "emergency_fund" if m["ef_gap"] > 0 else "goals_and_sip",
        "cut_pct": cut_pct, "ef_monthly_min": ef_min, "flex_cap": floor100(config.FLEX_MAX_SHARE * m["income"]),
        "needs_glide": {k: m.get("budget", {}).get(f, 0) for k, f in (("target", "needs_target"), ("over", "needs_over"), ("step", "needs_step_per_month"))},
    }


# ----------------------------------------------------------------------------------------------
# requirement 2: salary hike planner
# ----------------------------------------------------------------------------------------------
def salary_hike_plan(m_old: dict, new_salary: float, month: str) -> dict:
    old = m_old["income"]
    delta = new_salary - old
    if delta <= 0:
        return {"type": "hike", "decision": "no_increase", "old_salary": old, "new_salary": new_salary, "delta": delta}
    flex = m_old["flexible_avg"]
    old_flex_share = flex / old if old else 0.0
    cap_flex = max(0.0, old_flex_share * new_salary - flex)             # flexible share of income must not grow
    lifestyle = r100(min(config.HIKE_LIFESTYLE_SHARE * delta, cap_flex))
    rest = delta - lifestyle
    ef_part = r100(min(config.HIKE_EF_SHARE * delta, m_old["ef_gap"], rest))
    ins_gap = bool(m_old["insurance_gaps"])
    ins_part = r100(min(config.HIKE_INS_SHARE * delta, rest - ef_part)) if ins_gap else 0.0
    sip_part = max(0.0, delta - lifestyle - ef_part - ins_part)

    limits = {}
    if flex > 0:
        for c, v in m_old["flex_by_cat"].items():
            limits[c] = ceil100(v + lifestyle * v / flex)
    m_new = {**m_old, "income": new_salary}
    proposal = build_monthly_plan(
        m_new, month, limits=limits, sip_target=m_old["invest_monthly"] + sip_part, extra_savings=0.0)
    proposal["savings_target"] = ef_part                                   # the emergency top-up is the planned transfer
    return {
        "type": "hike", "decision": "plan", "old_salary": old, "new_salary": new_salary, "delta": delta,
        "allocation": {"emergency_fund_topup": ef_part, "insurance_budget": ins_part,
                       "sip_step_up": sip_part, "lifestyle": lifestyle},
        "ef_months_before": m_old["ef_months"], "ef_target_months": m_old["ef_target_months"],
        "flexible_limits": {"before": m_old["flex_by_cat"], "after": limits},
        "why_lifestyle_is_capped": lifestyle < r100(config.HIKE_LIFESTYLE_SHARE * delta),
        "monthly_plan_proposal": proposal,
        "actions": [a for a in [
            {"title": f"Move ₹{ef_part:,.0f} per month to your emergency fund", "kind": "transfer"} if ef_part else None,
            {"title": f"Raise your SIP by ₹{sip_part:,.0f} per month", "kind": "sip"} if sip_part else None,
            {"title": f"Set aside ₹{ins_part:,.0f} per month to close your insurance gap", "kind": "insurance"} if ins_part else None,
        ] if a],
    }


# ----------------------------------------------------------------------------------------------
# requirement 3: emergency recovery plan  (also used by the plan review when a plan was missed)
# ----------------------------------------------------------------------------------------------
def find_recovery_schedule(recover: float, m: dict, cuts, max_months: int, allow_sip_pause: bool = True):
    """Gentlest schedule: smallest cut first, then (only if still infeasible) pausing the SIP."""
    for pause in ([False, True] if allow_sip_pause else [False]):
        for c in cuts:
            cap = (m["free_cash_flow"] + m["flexible_avg"] * c + (m["invest_monthly"] if pause else 0.0)) * config.RECOVERY_CAPACITY_USE
            if cap <= 0:
                continue
            n = math.ceil(recover / cap)
            if n <= max_months:
                return {"cut_pct": c, "months": max(1, n), "sip_paused": pause, "capacity": round(cap, 2)}
    return None


def _schedule_table(recover: float, m: dict, opt: dict, start_month: str, ef_start: float, funded_from: str) -> list:
    n, c = opt["months"], opt["cut_pct"]
    per = ceil100(recover / n)
    rows, left, bal, mon = [], recover, ef_start, start_month
    limits = {k: ceil100(v * (1 - c)) for k, v in m["flex_by_cat"].items() if v > 0}
    for _ in range(n):
        pay = min(per, left)
        left -= pay
        bal += pay
        rows.append({"month": mon, "flexible_limits": limits, "to_recovery": round(pay, 2),
                     "sip": "paused" if opt["sip_paused"] else "continue",
                     "ef_balance" if funded_from == "emergency_fund" else "debt_left":
                         round(bal if funded_from == "emergency_fund" else left, 2)})
        mon = next_month(mon)
    return rows


def emergency_recovery_plan(m: dict, amount: float, start_month: str, funded_from: str = "emergency_fund",
                            insured_covered: float = 0.0, max_months: int = config.RECOVERY_MAX_MONTHS) -> dict:
    uncovered = max(0.0, amount - insured_covered)
    if uncovered <= 0:
        return {"type": "recovery", "decision": "no_plan_needed", "amount": amount, "insured_covered": insured_covered}
    ef_after = max(0.0, m["emergency_fund"] - uncovered) if funded_from == "emergency_fund" else m["emergency_fund"]
    gentle = find_recovery_schedule(uncovered, m, config.RECOVERY_CUTS, max_months)
    if gentle is None:
        cap = (m["free_cash_flow"] + m["flexible_avg"] * max(config.RECOVERY_CUTS) + m["invest_monthly"]) * config.RECOVERY_CAPACITY_USE
        return {"type": "recovery", "decision": "infeasible", "amount": amount, "uncovered": uncovered,
                "best_monthly_capacity": round(max(cap, 0.0), 2), "funded_from": funded_from,
                "suggestions": ["Look for extra income or a one-time sale to cover part of it.",
                                "Avoid revolving credit-card debt; prefer the cheapest regulated borrowing if needed.",
                                "Talk to your insurer or hospital about instalment options."]}
    options = {"gentle": {**gentle, "label": "Gentler plan"}}
    cap_fast = (m["free_cash_flow"] + m["flexible_avg"] * max(config.RECOVERY_CUTS)) * config.RECOVERY_CAPACITY_USE
    if cap_fast > 0:
        n_fast = max(1, math.ceil(uncovered / cap_fast))
        if n_fast < gentle["months"]:
            options["fast"] = {"cut_pct": max(config.RECOVERY_CUTS), "months": n_fast, "sip_paused": False,
                               "capacity": round(cap_fast, 2), "label": "Faster plan"}
    for name, opt in options.items():
        opt["monthly_recovery"] = ceil100(uncovered / opt["months"])
        opt["table"] = _schedule_table(uncovered, m, opt, start_month, ef_after, funded_from)
    return {
        "type": "recovery", "decision": "plan", "amount": amount, "insured_covered": insured_covered,
        "uncovered": uncovered, "start_month": start_month, "funded_from": funded_from, "ef_before": m["emergency_fund"], "ef_after": ef_after,
        "priority_note": ("Repay the credit card first: its interest is far higher than any saving return."
                          if funded_from == "credit_card" else None),
        "options": options, "recommended": "gentle",
        "order_of_steps": ["Pause new investing and SIP step-ups", "Trim flexible categories (fixed bills never touched)",
                           "Send the freed money to recovery", "Pause existing SIPs only if still short",
                           "Borrowing is a last resort"],
    }


# ----------------------------------------------------------------------------------------------
# requirement 4: invest-or-wait advisor
# ----------------------------------------------------------------------------------------------
def _months_between(d1: date, d2: date) -> int:
    return (d2.year - d1.year) * 12 + d2.month - d1.month


def split_by_horizon(amount: float, goals: list, risk: str, today: date | None = None) -> list:
    today = today or date.today()
    out, left = [], amount
    for g in sorted([g for g in goals if g.get("deadline")], key=lambda g: g["deadline"]):
        months = max(1, _months_between(today, date.fromisoformat(str(g["deadline"])[:10])))
        need = ceil100(g["target_amount"] / months)
        put = min(left, need)
        if put <= 0:
            continue
        kind = "fd_rd" if months <= 12 else "debt_short" if months <= 36 else "hybrid" if months <= 60 else "index_sip"
        out.append({"purpose": f"Goal: {g['name']}", "bucket": kind, "amount": put, "horizon_months": months,
                    "platforms": platforms_for(kind)})
        left -= put
    if left >= 100:
        kind = "fd_rd" if risk == "low" else "index_sip"
        out.append({"purpose": "Long-term wealth", "bucket": kind, "amount": floor100(left), "horizon_months": 60,
                    "platforms": platforms_for(kind)})
    return out


def invest_advisor(m: dict, goals: list, risk: str, persona: str | None, recent_events: list,
                   instrument: str | None = None, today: date | None = None) -> dict:
    checks = {
        "emergency_fund": (cover_of(m) or 0) >= config.EF_MIN_MONTHS,
        "high_interest_debt": not m["high_interest_debt"],
        "emi_load": m["emi_ratio"] <= config.EMI_RATIO_LIMIT,
        "recent_large_expense": not recent_events,
        "health_cover": m["has_health_cover"],
        "positive_free_cash_flow": m["free_cash_flow"] > 0,
    }
    reasons = {
        "emergency_fund": f"The money you can reach covers {cover_of(m) or 0:.1f} months of commitments; build at least {config.EF_MIN_MONTHS} first (target {m['ef_target_months']}).",
        "high_interest_debt": "You have a loan above 12% interest; repaying it beats most investment returns.",
        "emi_load": f"Your EMIs are {m['emi_ratio']:.0%} of income (limit 40%).",
        "recent_large_expense": "You had a large expense or emergency in the last 3 months; let the recovery finish first.",
        "health_cover": "You have no health insurance listed; protect against medical shocks first.",
        "positive_free_cash_flow": "You have no free cash flow after your current commitments.",
    }
    failed = [k for k, ok in checks.items() if not ok]
    base = {"type": "invest", "checks": checks, "instrument_asked": instrument}
    if instrument in ("trading", "intraday", "f&o", "options", "futures"):
        base["trading_warning"] = ("Trading (intraday, futures and options) is not recommended for beginners; "
                                   "SEBI studies have found that most individual traders lose money.")
    if failed:
        capacity = max(m["safe_to_save"], 0.0)
        eta = None
        if "emergency_fund" in failed and capacity > 0:
            eta = math.ceil(max(0.0, config.EF_MIN_MONTHS * m["committed"] - m["emergency_fund"]) / capacity)
        return {**base, "decision": "not_now", "failed": failed, "reasons": [reasons[k] for k in failed],
                "eta_months_for_emergency_gate": eta,
                "interim_advice": ("Finish your recovery plan first; every spare rupee goes there."
                                   if "recent_large_expense" in failed else
                                   "Keep adding to your emergency fund; a recurring deposit is the best use of spare cash."
                                   if m["safe_to_save"] > 0 else "Fix the budget first; there is nothing spare yet."),
                "interim_amount": 0.0 if "recent_large_expense" in failed else m["safe_to_save"],
                "platforms": platforms_for("fd_rd")}
    cap = m["budget"]["invest_room"] if "budget" in m else m["free_cash_flow"]                                        # never above 25 % of salary in total
    amount = floor100(min(config.INVEST_SHARE * m["free_cash_flow"], cap))
    out = {**base, "decision": "go", "amount": amount, "split": split_by_horizon(amount, goals, risk, today)}
    if instrument == "stocks":
        out["stocks_cap"] = {"min": floor100(0.05 * amount), "max": floor100(0.10 * amount),
                             "note": "Direct stocks only from surplus after goals; 5 to 10 percent of the investable amount.",
                             "platforms": platforms_for("stocks")}
    return out


# ----------------------------------------------------------------------------------------------
# requirement 6: EMI versus full payment
# ----------------------------------------------------------------------------------------------
def monthly_emi(price: float, annual_rate: float, months: int) -> float:
    if months <= 0:
        return price
    r = annual_rate / 12 / 100
    if r == 0:
        return price / months
    f = (1 + r) ** months
    return price * r * f / (f - 1)


def emi_vs_full(m: dict, price: float, tenure_months: int = 12, annual_rate: float | None = None,
                processing_fee: float = 0.0, discount_lost: float = 0.0, available_cash: float | None = None,
                item: str = "the item") -> dict:
    rate = 14.0 if annual_rate is None else annual_rate                    # typical consumer-EMI rate if not given
    emi = monthly_emi(price, rate, tenure_months)
    emi_total_cost = emi * tenure_months + processing_fee + discount_lost
    extra_cost = emi_total_cost - price
    if available_cash is None and m["latest_balance"] is not None:
        held_in_account = str(m["ef_held_in"]).lower() in ("savings", "savings account", "account")
        available_cash = max(0.0, m["latest_balance"] - m["committed"] - (m["emergency_fund"] if held_in_account else 0.0))
    full_ok = None if available_cash is None else price <= available_cash
    new_ratio = (m["emi_total"] + emi) / m["income"]
    emi_ok = new_ratio <= config.EMI_RATIO_LIMIT and emi <= config.EMI_NEW_MAX_FCF_SHARE * max(m["free_cash_flow"], 0.0)

    if full_ok:
        if extra_cost > 0:
            decision, why = "pay_full", f"You can pay in full without touching your emergency fund, and the EMI would cost ₹{extra_cost:,.0f} extra."
        elif emi_ok:
            decision, why = "emi", "This EMI costs nothing extra and keeps your cash free, so it is fine."
        else:
            decision, why = "pay_full", "You can pay in full, and this EMI would be too heavy for your monthly budget even though it is free."
    elif full_ok is None:
        if extra_cost <= 0 and emi_ok:
            decision, why = "emi", "The EMI carries no extra cost and fits your budget."
        else:
            decision, why = "need_balance", "Upload a recent statement (or tell me your spare cash) so I can check if you can pay in full."
    elif (m["latest_balance"] is not None and m["latest_balance"] - m["committed"] >= price
          and (extra_cost > 0 or not emi_ok)
          and (m["emergency_fund"] - max(0.0, price - (available_cash or 0.0))) >= m["committed"]):
        dip = max(0.0, price - (available_cash or 0.0))
        left = m["emergency_fund"] - dip
        months_left = left / m["committed"] if m["committed"] else None
        rebuild = math.ceil(dip / m["safe_to_save"]) if m["safe_to_save"] > 0 else None
        decision = "pay_full_from_fund"
        why = (f"You can pay in full. It uses about ₹{dip:,.0f} of your emergency fund, leaving about {months_left:.1f} months of cover"
               + (f", and at your safe-to-save rate you would top it back up in about {rebuild} months." if rebuild else ".")
               + " It is your money and your call; this just shows the cost.")
        return _purchase(item, price, emi, rate, tenure_months, emi_total_cost, extra_cost, True, emi_ok,
                         new_ratio, available_cash, decision, why)
    elif emi_ok:
        decision, why = "emi", ("Paying in full would dip into your emergency fund or next month's bills; "
                                f"the EMI of ₹{emi:,.0f} fits your budget.")
    else:
        saving = m["safe_to_save"]
        wait = math.ceil(price / saving) if saving > 0 else None
        decision = "wait_or_cheaper"
        why_full = (f"your spare cash after next month's bills is about ₹{available_cash:,.0f}, less than ₹{price:,.0f}"
                    if available_cash is not None else "paying in full is not possible right now")
        if new_ratio > config.EMI_RATIO_LIMIT:
            why_emi = f"the EMI would push your EMI load to {new_ratio:.0%} of income (limit 40%)"
        else:
            share = emi / max(m["free_cash_flow"], 1.0)
            why_emi = f"the EMI of ₹{emi:,.0f} would take {share:.0%} of your free cash flow (limit {config.EMI_NEW_MAX_FCF_SHARE:.0%})"
        why = f"Neither option fits right now: {why_full}, and {why_emi}."
        return _purchase(item, price, emi, rate, tenure_months, emi_total_cost, extra_cost, full_ok, emi_ok,
                         new_ratio, available_cash, decision, why, wait_months=wait)
    return _purchase(item, price, emi, rate, tenure_months, emi_total_cost, extra_cost, full_ok, emi_ok,
                     new_ratio, available_cash, decision, why)


def _purchase(item, price, emi, rate, tenure, total, extra, full_ok, emi_ok, new_ratio, cash, decision, why,
              wait_months=None):
    return {"type": "purchase", "item": item, "price": price, "decision": decision, "why": why,
            "emi": {"monthly": round(emi, 2), "rate": rate, "tenure_months": tenure, "total_cost": round(total, 2),
                    "extra_cost": round(extra, 2), "new_emi_ratio": round(new_ratio, 3), "fits_budget": bool(emi_ok)},
            "full_payment": {"affordable": full_ok, "available_cash": None if cash is None else round(cash, 2)},
            "wait_months": wait_months}


# ----------------------------------------------------------------------------------------------
# requirement 7: new-earner blueprint
# ----------------------------------------------------------------------------------------------
def new_earner_blueprint(m: dict, goals: list) -> dict:
    income = m["income"]
    committed = m["committed"] or 0.5 * income                             # no costs given: assume half of income
    surplus = income - m["fixed_total"] - m["emi_total"] - m["flexible_avg"] - m["invest_monthly"]
    ef_month = floor100(max(0.0, 0.60 * surplus))
    rd_month = floor100(max(0.0, 0.25 * surplus))
    eta3 = math.ceil(config.EF_MIN_MONTHS * committed / ef_month) if ef_month else None
    eta6 = math.ceil(config.EF_TARGET_MONTHS * committed / ef_month) if ef_month else None
    flex_share = m["flexible_avg"] / income if income else 0.0
    return {
        "type": "blueprint", "income": income, "surplus": round(surplus, 2),
        "emergency_fund": {"target_3_months": round(3 * committed, 2), "target_6_months": round(6 * committed, 2),
                           "monthly_contribution": ef_month, "months_to_3": eta3, "months_to_6": eta6},
        "spend_split": {"fixed": round((m["fixed_total"] + m["emi_total"]) / income, 3), "flexible": round(flex_share, 3),
                        "saving": round(max(0.0, surplus) / income, 3),
                        "reference_50_30_20": {"needs": 0.5, "wants": 0.3, "savings": 0.2}},
        "flexible_cap_suggestion": floor100(0.30 * income) if flex_share > 0.30 else None,
        "recurring_deposit": rd_month,
        "first_goal": goals[0]["name"] if goals else None,
        "protection": ["Health insurance is the first cover to get."] if not m["has_health_cover"] else [],
        "warnings": ["Your listed costs are above your income; double-check the numbers."] if surplus < 0 else [],
        "timeline": ["Week 1: set one goal", "Week 3: start a recurring deposit", "Month 2: automate bills",
                     "Month 3: start a small SIP once the emergency fund reaches 3 months",
                     "Month 5: review insurance", "Month 6: build credit history carefully"],
    }
