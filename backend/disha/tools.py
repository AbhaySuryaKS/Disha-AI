"""Deterministic logic used by the Acquisition agent. No LLM does any maths here.

The only optional LLM use is classify_expense_label() for labels the keyword rules don't know.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

from . import config
from .schemas import OnboardingForm


# ---------------------------------------------------------------------------------------
# 1. expense label -> fixed / flexible, and -> statement category
# ---------------------------------------------------------------------------------------
class LabelClass(BaseModel):
    type: Literal["fixed", "flexible"]


def _best_match(label: str, keywords: list[str]) -> int:
    """Length of the longest keyword contained in the label (0 = no match)."""
    return max((len(k) for k in keywords if config.has_kw(label, k)), default=0)


def rule_classify(label: str) -> Optional[str]:
    lab = label.strip().lower()
    fixed, flex = _best_match(lab, config.FIXED_KEYWORDS), _best_match(lab, config.FLEXIBLE_KEYWORDS)
    if fixed == 0 and flex == 0:
        return None
    return "flexible" if flex > fixed else "fixed"      # tie -> fixed (safer: never trimmed in a crisis)


def classify_expense_label(label: str, llm=None) -> tuple[str, str]:
    """Returns (type, source) where source is 'rule', 'llm' or 'default'."""
    rule = rule_classify(label)
    if rule:
        return rule, "rule"
    if llm is not None:
        try:
            res = llm.with_structured_output(LabelClass).invoke(
                f"Is the monthly expense '{label}' a FIXED cost (must be paid every month, like rent) "
                f"or a FLEXIBLE cost (can be reduced, like outings)? Answer with the type only.")
            return res.type, "llm"
        except Exception:
            pass
    return "flexible", "default"                        # unknown -> ask the user to confirm


def label_category(label: str) -> str:
    lab = label.strip().lower()
    for kw, cat in config.LABEL_TO_CATEGORY:
        if config.has_kw(lab, kw):
            return cat
    return "other"


# ---------------------------------------------------------------------------------------
# 2. declared vs actual
# ---------------------------------------------------------------------------------------
def compare_declared_actual(expenses: list[dict], actuals: dict) -> list[dict]:
    """Group declared items by statement category and compare with the 3-month average."""
    avg = actuals.get("avg_by_category", {})
    grouped: dict[str, dict] = {}
    for e in expenses:
        g = grouped.setdefault(e["category"], {"labels": [], "declared": 0.0})
        g["labels"].append(e["label"])
        g["declared"] += e["amount_monthly"]
    rows = []
    for cat, g in grouped.items():
        if cat == "other":
            continue                                    # can't compare what we can't map
        declared, actual = g["declared"], avg.get(cat, 0.0)
        diff = actual - declared
        pct = diff / declared if declared else 0.0
        flagged = bool(declared) and abs(pct) > config.MISMATCH_PCT and abs(diff) >= config.MISMATCH_MIN_ABS
        rows.append({"category": cat, "labels": g["labels"], "declared": round(declared, 2),
                     "actual_avg": round(actual, 2), "difference": round(diff, 2),
                     "difference_pct": round(pct * 100, 1), "flagged": flagged,
                     "message": (f"You entered ₹{declared:,.0f} for {', '.join(g['labels'])}, but your statements "
                                 f"show about ₹{actual:,.0f} per month.") if flagged else ""})
    return sorted(rows, key=lambda r: -abs(r["difference"]))


# ---------------------------------------------------------------------------------------
# 3. profile numbers, signals and persona
# ---------------------------------------------------------------------------------------
def financial_profile(form: OnboardingForm, expenses: list[dict]) -> dict:
    """Everything the other agents need, computed from the form (declared values)."""
    has_loans = bool(form.loans)
    # if loans are listed separately, don't count a "loan/emi" expense line twice
    countable = [e for e in expenses if not (has_loans and e["category"] == "loan_emi")]
    fixed_total = sum(e["amount_monthly"] for e in countable if e["type"] == "fixed")
    flex_total = sum(e["amount_monthly"] for e in countable if e["type"] == "flexible")
    emi_total = sum(l.emi for l in form.loans)
    invest_monthly = sum(i.amount_monthly for i in form.investments)

    # insurance: salary-deducted premiums are already out of in-hand pay, so they are NOT an extra outflow
    premium_self = sum(p.monthly_premium for p in form.insurance if p.paid_via == "self")
    coverage: dict[str, int] = {}
    for p in form.insurance:
        coverage[p.type] = coverage.get(p.type, 0) + p.count
    notes = [f"'{p.type}' premium is paid both ways: tell us which part is deducted from salary "
             f"so it isn't counted twice." for p in form.insurance if p.paid_via == "both"]
    gaps = []
    if "health" not in coverage:
        gaps.append("No personal health insurance listed.")
    if (form.dependants > 0 or form.supports_family) and "term_life" not in coverage:
        gaps.append("You support others but no term life cover is listed.")

    committed = fixed_total + emi_total
    ef_months = (form.emergency_fund.amount / committed) if committed else None
    return {
        "income": form.monthly_salary,
        "fixed_total": round(fixed_total, 2), "flexible_total": round(flex_total, 2),
        "emi_total": round(emi_total, 2), "investments_monthly": round(invest_monthly, 2),
        "insurance_self_paid_monthly": round(premium_self, 2),
        "insurance_coverage": coverage, "insurance_gaps": gaps, "insurance_notes": notes,
        "emergency_fund": form.emergency_fund.amount,
        "emergency_months": round(ef_months, 1) if ef_months is not None else None,
        "emi_ratio": round(emi_total / form.monthly_salary, 3),
        "declared_free_cash_flow": round(form.monthly_salary - fixed_total - flex_total - emi_total
                                         - premium_self - invest_monthly, 2),
        "goals": [g.model_dump(mode="json") for g in form.goals],
    }


def compute_signals(form: OnboardingForm, tx_count: int, actuals: dict, months_of_data: int,
                    salary_credits: int, profile: dict) -> dict:
    income = form.monthly_salary
    avg = actuals.get("avg_by_category", {})
    spend_ex_invest = sum(v for k, v in avg.items() if k != "investment")
    have_data = bool(avg)
    savings_rate = (income - spend_ex_invest) / income if have_data else None
    family_ratio = avg.get("family_transfer", 0.0) / income if have_data else 0.0
    flex_share = profile["flexible_total"] / income
    return {
        "months_of_data": months_of_data, "salary_credits": salary_credits,
        "savings_rate": round(savings_rate, 3) if savings_rate is not None else None,
        "family_ratio": round(family_ratio, 3), "flexible_share": round(flex_share, 3),
        "has_investment_debits": avg.get("investment", 0.0) > 0 or form.invests,
        "tx_count": tx_count,
    }


def detect_persona(form: OnboardingForm, s: dict) -> tuple[str, list[str]]:
    """Transparent rules (v1). Order matters: first match wins."""
    from datetime import date
    reasons: list[str] = []
    months_since_start = None
    if form.earning_start_date:
        d = date.today()
        months_since_start = (d.year - form.earning_start_date.year) * 12 + d.month - form.earning_start_date.month

    if months_since_start is None and s["tx_count"] == 0:
        return "Unclassified", ["No earning start date and no statements yet; upload statements to get a persona."]

    short_history = (months_since_start is not None and months_since_start < config.NEWCOMER_MAX_MONTHS) or \
                    (months_since_start is None and s["months_of_data"] < config.NEWCOMER_MAX_MONTHS
                     and s["salary_credits"] < config.NEWCOMER_MIN_SALARY_CREDITS)
    if short_history:
        reasons.append("Earning for under 12 months or fewer than 4 salary credits seen.")
        return "Newcomer", reasons

    if s["family_ratio"] >= config.SENDER_FAMILY_RATIO or (form.supports_family and s["family_ratio"] >= 0.10):
        reasons.append(f"About {s['family_ratio']*100:.0f}% of income goes to family every month.")
        return "Sender", reasons

    sr = s["savings_rate"]
    if sr is not None and sr < config.SPENDER_SAVINGS_RATE and s["flexible_share"] > config.SPENDER_FLEX_SHARE:
        reasons.append(f"Savings rate is {sr*100:.0f}% and flexible spending is {s['flexible_share']*100:.0f}% of income.")
        return "Anxious Spender", reasons

    if sr is not None and sr > config.SAVER_SAVINGS_RATE and not s["has_investment_debits"]:
        reasons.append(f"Savings rate is {sr*100:.0f}% but no investments are listed or seen in statements.")
        return "Confused Saver", reasons

    reasons.append("No single pattern stands out; treated as a balanced profile.")
    return "Balanced", reasons


# ---------------------------------------------------------------------------------------
# 4. eligibility (called by other agents before they propose a product)
# ---------------------------------------------------------------------------------------
def check_eligibility(profile: dict, signals: dict, product: str, dependants: int = 0) -> dict:
    reasons: list[str] = []
    status = "eligible"
    if product == "rd":
        if profile["declared_free_cash_flow"] <= 0:
            status, reasons = "not_yet", ["Declared free cash flow is zero or negative."]
    elif product == "sip":
        m = profile["emergency_months"]
        if m is None or m < config.MIN_EMERGENCY_MONTHS_FOR_SIP:
            status = "not_yet"
            reasons.append(f"Emergency fund covers {m if m is not None else 0} months; "
                           f"build at least {config.MIN_EMERGENCY_MONTHS_FOR_SIP} first.")
        if profile["emi_ratio"] > config.EMI_RATIO_LIMIT:
            status = "not_yet"
            reasons.append("EMIs are above 40% of income.")
    elif product == "health_insurance":
        if "health" in profile["insurance_coverage"]:
            reasons.append("You already have health cover; compare before adding more.")
    elif product == "term_insurance":
        if dependants == 0 and not profile["insurance_gaps"]:
            status, reasons = "optional", ["No dependants listed; term cover is optional for now."]
    elif product == "personal_loan":
        if signals["salary_credits"] < config.MIN_SALARY_CREDITS_FOR_LOAN:
            status = "not_yet"
            reasons.append(f"Only {signals['salary_credits']} salary credits seen; "
                           f"{config.MIN_SALARY_CREDITS_FOR_LOAN}+ needed.")
        if profile["emi_ratio"] > config.EMI_RATIO_LIMIT:
            status = "not_yet"
            reasons.append("EMIs are already above 40% of income.")
    else:
        return {"product": product, "status": "unknown", "reasons": ["Unknown product."]}
    return {"product": product, "status": status, "reasons": reasons}
