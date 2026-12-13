"""Loads everything Agent 2 needs (from what Agent 1 stored) and computes the shared metrics.

All maths lives here and in planners.py / review.py. No LLM is involved in any number.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from .. import config
from ..commitments import enrich
from ..db import Repo
from ..edits import apply_due
from ..ingestion import monthly_actuals
from .position import changes as _changes, position as _position, recurring_streams


# ----------------------------------------------------------------------------------------------
def r100(x: float) -> float:            # nearest 100
    return float(round(x / 100.0) * 100)


def ceil100(x: float) -> float:
    return float(math.ceil(round(x, 6) / 100.0) * 100)


def floor100(x: float) -> float:
    return float(math.floor(round(x, 6) / 100.0) * 100)


def next_month(month: str) -> str:
    return str(pd.Period(month, "M") + 1)


@dataclass
class Context:
    user_id: str
    form: dict
    profile: dict
    signals: dict
    expenses: list
    tx: pd.DataFrame
    actuals: dict
    cat_avg: dict = field(default_factory=dict)
    group_override: dict = field(default_factory=dict)
    repo: Repo | None = None


def load_context(repo: Repo, user_id: str) -> Context | None:
    apply_due(repo, user_id)
    form = repo.get_form(user_id)
    if not form:
        return None
    raw = form
    form = enrich(raw, date.today())
    profile, signals = repo.get_derived(user_id)
    gone = [p for p in raw.get("insurance", []) if p not in form["insurance"]]
    if gone and profile:
        profile["insurance_self_paid_monthly"] = max(0.0, profile.get("insurance_self_paid_monthly", 0.0)
                                                      - sum(float(p.get("premium") or 0) / {"monthly": 1, "quarterly": 3, "yearly": 12}.get(p.get("frequency"), 12)
                                                            for p in gone if p.get("paid_via") != "salary_deduction"))
    expenses = repo.get_expense_items(user_id)
    tx = repo.get_transactions(user_id)
    actuals = monthly_actuals(tx)
    ctx = Context(user_id, form, profile, signals, expenses, tx, actuals, repo=repo)
    ctx.cat_avg = _category_averages(ctx)
    ctx.group_override = _group_overrides(expenses)
    return ctx


def _declared_by_category(ctx: Context) -> dict:
    out: dict[str, float] = {}
    has_loans = bool(ctx.form.get("loans"))
    for e in ctx.expenses:
        if has_loans and e["category"] == "loan_emi":
            continue                                    # the loan list is the source for EMIs
        out[e["category"]] = out.get(e["category"], 0.0) + e["amount_monthly"]
    out["loan_emi"] = sum(l["emi"] for l in ctx.form.get("loans", []))
    out["investment"] = out.get("investment", 0.0) + sum(i["amount_monthly"] for i in ctx.form.get("investments", []))
    ins = ctx.profile.get("insurance_self_paid_monthly", 0.0)
    if ins:
        out["insurance"] = max(out.get("insurance", 0.0), ins)
    return {k: v for k, v in out.items() if v}


def _category_averages(ctx: Context) -> dict:
    """Per-category monthly average: real statements if we have them, otherwise the declared form."""
    declared = _declared_by_category(ctx)
    if ctx.tx.empty or not ctx.actuals["avg_by_category"]:
        return declared
    avg = dict(ctx.actuals["avg_by_category"])
    # salary-deducted or yearly premiums may not appear in statements; never go below the declared self-paid premium
    avg["insurance"] = max(avg.get("insurance", 0.0), declared.get("insurance", 0.0))
    avg["loan_emi"] = max(avg.get("loan_emi", 0.0), declared.get("loan_emi", 0.0))
    avg["investment"] = max(avg.get("investment", 0.0), declared.get("investment", 0.0))
    return {k: v for k, v in avg.items() if v}


def _group_overrides(expenses: list) -> dict:
    """If the user tagged a category fixed/flexible themselves, respect it."""
    seen: dict[str, set] = {}
    for e in expenses:
        if e["category"] != "other":
            seen.setdefault(e["category"], set()).add(e["type"])
    return {c: next(iter(t)) for c, t in seen.items() if len(t) == 1}


def group_of(cat: str, override: dict) -> str:
    if cat == "loan_emi":
        return "emi"
    if cat in config.SAVING_CATS:
        return "saving"
    if cat in config.IRREGULAR_CATS:
        return "irregular"
    if cat in override and cat in (config.FIXED_CATS | config.FLEX_CATS):
        return override[cat]
    if cat in config.FIXED_CATS:
        return "fixed"
    return "flexible"


# ----------------------------------------------------------------------------------------------
def apply_salary_rules(income: float, fixed: float, emi: float, sip: float, limits: dict) -> tuple[dict, float]:
    """Cap personal spending at 15 % of salary, then make room for the 10 % emergency-fund contribution. Returns (limits, capacity)."""
    cap = config.FLEX_MAX_SHARE * income
    total = sum(limits.values())
    if total > cap > 0:
        limits = {c: floor100(v * cap / total) for c, v in limits.items()}
        total = sum(limits.values())
    ef_min = floor100(config.EF_MONTHLY_SHARE * income)
    capacity = income - fixed - emi - sip - total
    if capacity < ef_min and total > 0:
        cut = min(total, ef_min - max(0.0, capacity))
        limits = {c: floor100(v * (total - cut) / total) for c, v in limits.items()}
        capacity = income - fixed - emi - sip - sum(limits.values())
    return limits, capacity


def _safe(income, fixed, emi, sip, flexible):
    _, capacity = apply_salary_rules(income, fixed, emi, sip, {c: ceil100(v) for c, v in flexible.items() if v > 0})
    return max(floor100(max(0.0, config.SAFE_SAVE_SHARE * capacity)), min(floor100(config.EF_MONTHLY_SHARE * income), floor100(max(0.0, capacity))))


def compute_metrics(ctx: Context, income_override: float | None = None) -> dict:
    f, p = ctx.form, ctx.profile
    income = float(income_override if income_override is not None else f["monthly_salary"])
    groups = {"fixed": {}, "flexible": {}, "emi": {}, "saving": {}, "irregular": {}}
    for cat, v in ctx.cat_avg.items():
        groups[group_of(cat, ctx.group_override)][cat] = v

    fixed_total = sum(groups["fixed"].values())
    flexible_avg = sum(groups["flexible"].values())
    emi_total = sum(groups["emi"].values())
    invest_monthly = groups["saving"].get("investment", 0.0)          # existing SIP / RD commitments
    irregular = sum(groups["irregular"].values())
    total_spend = fixed_total + flexible_avg + emi_total + irregular           # investments count as saving
    fcf = income - fixed_total - emi_total - flexible_avg - invest_monthly     # normalised: irregular excluded
    committed = fixed_total + emi_total

    streams = recurring_streams(ctx.tx)
    if any(x["kind"] == "emi" for x in streams):
        emi_total = sum(x["amount"] for x in streams if x["kind"] == "emi" and x["status"] != "ended")
    if any(x["kind"] == "sip" for x in streams):
        invest_monthly = sum(x["amount"] for x in streams if x["kind"] == "sip" and x["status"] != "ended")
    latest_ym = ctx.tx["txn_date"].max().strftime("%Y-%m") if ctx.tx is not None and len(ctx.tx) else None
    for a in (ctx.repo.get_adjustments(ctx.user_id) if ctx.repo else []):
        if a.get("kind") == "monthly_cost" and (latest_ym is None or latest_ym <= a.get("from_month", "0000-00")):
            fixed_total += float(a["amount"])
    fcf = income - fixed_total - emi_total - flexible_avg - invest_monthly
    committed = fixed_total + emi_total
    total_spend = fixed_total + flexible_avg + emi_total + irregular
    needs_target = config.NEEDS_TARGET_SHARE * income
    needs_over = max(0.0, fixed_total - needs_target)
    flex_allow = config.FLEX_MAX_SHARE * income
    bank, months_seen = 0.0, 0
    if ctx.tx is not None and len(ctx.tx):
        t = ctx.tx
        t = t[t["category"].isin(list(config.FLEX_CATS))]
        spent = t.groupby(t["txn_date"].dt.strftime("%Y-%m"))["debit"].sum()
        all_months = sorted(ctx.tx["txn_date"].dt.strftime("%Y-%m").unique())
        months_seen = len(all_months)
        for mo in all_months:
            bank = max(0.0, bank + flex_allow - float(spent.get(mo, 0.0)))
    budget = {
        "invest_max": floor100(config.INVEST_MAX_SHARE * income), "invest_room": floor100(max(0.0, config.INVEST_MAX_SHARE * income - invest_monthly)),
        "ef_monthly_min": floor100(config.EF_MONTHLY_SHARE * income),
        "flex_max": floor100(flex_allow), "flex_banked": floor100(bank), "flex_bank_months": months_seen,
        "needs_target": floor100(needs_target), "needs_actual": round(fixed_total, 2), "needs_over": round(needs_over, 2),
        "needs_step_per_month": r100(needs_over / config.NEEDS_GLIDE_MONTHS) if needs_over else 0.0,
        "flex_over": round(max(0.0, flexible_avg - flex_allow), 2),
    }
    ef = float(f.get("emergency_fund", {}).get("amount") or 0) if f.get("emergency_fund", {}).get("has_fund") else 0.0
    irregular_income = f.get("employment_type") in ("business", "freelance")
    ef_target_months = config.EF_TARGET_MONTHS_IRREGULAR if irregular_income else config.EF_TARGET_MONTHS
    ef_months = ef / committed if committed else None
    loans = f.get("loans", [])
    cov = p.get("insurance_coverage", {})
    m = {
        "income": income, "income_detected": ctx.actuals.get("avg_income", 0.0),
        "fixed_total": round(fixed_total, 2), "flexible_avg": round(flexible_avg, 2),
        "emi_total": round(emi_total, 2), "invest_monthly": round(invest_monthly, 2),
        "irregular_avg": round(irregular, 2), "total_spend": round(total_spend, 2),
        "savings_rate": round((income - total_spend) / income, 3) if income else 0.0,
        "free_cash_flow": round(fcf, 2),
        "safe_to_save": _safe(income, fixed_total, emi_total, invest_monthly, groups["flexible"]),
        "committed": round(committed, 2), "budget": budget,
        "transferred_to_savings": round(float(ctx.tx.loc[ctx.tx["category"].isin(list(config.SAVING_CATS)), "debit"].sum()), 2) if ctx.tx is not None and len(ctx.tx) else 0.0,
        "emergency_fund": ef, "ef_months": round(ef_months, 2) if ef_months is not None else None,
        "ef_target_months": ef_target_months,
        "ef_target_amount": round(ef_target_months * committed, 2),
        "ef_gap": round(max(0.0, ef_target_months * committed - ef), 2),
        "emi_ratio": round(emi_total / income, 3) if income else 0.0,
        "has_data": bool(ctx.actuals["months_used"]), "months_used": ctx.actuals["months_used"],
        "latest_balance": ctx.repo.latest_balance(ctx.user_id) if ctx.repo else None,
        "ef_held_in": f.get("emergency_fund", {}).get("held_in", ""),
        "flex_by_cat": {k: round(v, 2) for k, v in groups["flexible"].items()},
        "fixed_by_cat": {k: round(v, 2) for k, v in groups["fixed"].items()},
        "high_interest_debt": [l for l in loans if (l.get("interest_rate") or 0) >= config.HIGH_INTEREST_RATE],
        "has_health_cover": "health" in cov, "insurance_gaps": p.get("insurance_gaps", []),
        "dependants": f.get("dependants", 0), "supports_family": f.get("supports_family", False),
        "persona": ctx.profile.get("persona"),
    }
    pos = _position(m, f, ctx.tx)
    m["position"], m["liquid"], m["cover_months"] = pos, pos["liquid"], pos["cover_months"]
    if pos["liquid"] is not None and m["committed"]:
        m["ef_months"] = pos["cover_months"]
        m["ef_gap"] = round(max(0.0, m["ef_target_amount"] - pos["liquid"]))
        m["emergency_fund_reachable"] = pos["liquid"]
    m["streams"] = streams
    m["changes"] = _changes(ctx.tx, streams, income)
    return m


def cover_of(m: dict):
    """Months the user can keep paying commitments from money they can actually reach (bank + emergency fund)."""
    c = m.get("cover_months")
    return c if c is not None else m.get("ef_months")




def health_score(m: dict, last_review_score: float | None = None) -> dict:
    """Five sub-scores of 20 points each, all visible to the user (not a black box)."""
    sr = max(0.0, min(1.0, m["savings_rate"] / 0.20)) * 20
    ef_t = m["ef_target_months"]
    ef = max(0.0, min(1.0, (cover_of(m) or 0) / ef_t)) * 20
    r = m["emi_ratio"]
    emi = 20.0 if r <= 0.20 else max(0.0, 20 * (1 - (r - 0.20) / 0.30))
    needs_term = m["dependants"] > 0 or m["supports_family"]
    ins = (10 if m["has_health_cover"] else 0) + (10 if (not needs_term or not any("term life" in g for g in m["insurance_gaps"])) else 0)
    disc = (last_review_score / 100 * 20) if last_review_score is not None else 10.0
    parts = {"savings_rate": round(sr, 1), "emergency_fund": round(ef, 1), "emi_load": round(emi, 1),
             "insurance": float(ins), "budget_discipline": round(disc, 1)}
    pos = m.get("position") or {}
    return {"total": round(sum(parts.values())), "parts": parts, "ready": bool(pos.get("score_ready", True)), "missing": pos.get("missing", [])}
