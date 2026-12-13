"""Turns a computed result into plain language.

Default: deterministic templates (works with no LLM, never invents a number).
Optional: an LLM rewrites the template text more warmly; every number in its answer must already exist
in the result, otherwise we fall back to the template. The LLM never does any maths.
"""
from __future__ import annotations

import re

DISCLAIMER = "This is educational guidance based on your own data, not financial advice."


def inr(x) -> str:
    return f"₹{x:,.0f}"


RENDERERS: dict = {}          # other agents register their own renderers here: RENDERERS["trust"] = fn


def render(p: dict) -> str:
    t = p.get("type")
    if t in RENDERERS:
        return RENDERERS[t](p)
    return {"hike": _hike, "recovery": _recovery, "invest": _invest, "purchase": _purchase,
            "blueprint": _blueprint, "summary": _summary}.get(t, lambda _p: "I could not build an answer for that.")(p)


def _hike(p):
    if p["decision"] == "no_increase":
        return f"Your new salary ({inr(p['new_salary'])}) is not higher than the current one ({inr(p['old_salary'])}), so there is no extra money to plan."
    a = p["allocation"]
    parts = []
    if a["emergency_fund_topup"]:
        parts.append(f"{inr(a['emergency_fund_topup'])} to your emergency fund (it covers {p['ef_months_before'] or 0:.1f} of {p['ef_target_months']} target months)")
    if a["sip_step_up"]:
        parts.append(f"{inr(a['sip_step_up'])} more into your SIP")
    if a["insurance_budget"]:
        parts.append(f"{inr(a['insurance_budget'])} to close your insurance gap")
    s = (f"Congratulations on the raise: {inr(p['old_salary'])} to {inr(p['new_salary'])}, an extra {inr(p['delta'])} a month. "
         f"Suggested use: {'; '.join(parts)}; and {inr(a['lifestyle'])} for lifestyle.")
    if p["why_lifestyle_is_capped"]:
        s += " The lifestyle share is kept so that your flexible spending does not grow faster than your income."
    return s


def _recovery(p):
    if p["decision"] == "no_plan_needed":
        return "Insurance covers the whole amount, so no recovery plan is needed."
    if p["decision"] == "infeasible":
        return (f"This {inr(p['uncovered'])} expense is more than you can rebuild in 24 months at your current budget "
                f"(about {inr(p['best_monthly_capacity'])} a month is possible). " + " ".join(p["suggestions"]))
    g = p["options"]["gentle"]
    s = (f"For the {inr(p['uncovered'])} that insurance did not cover, the gentlest plan takes {g['months']} months: "
         f"{inr(g['monthly_recovery'])} a month")
    s += f", trimming flexible spending by {g['cut_pct']:.0%}." if g["cut_pct"] else " with no cuts needed."
    if g["sip_paused"]:
        s += " Your SIP is paused until you are done."
    if "fast" in p["options"]:
        f = p["options"]["fast"]
        s += f" A faster option finishes in {f['months']} months by trimming flexible spending by {f['cut_pct']:.0%}."
    if p.get("priority_note"):
        s += " " + p["priority_note"]
    return s + " Fixed bills are never touched."


def _invest(p):
    pre = (p.get("trading_warning") + " ") if p.get("trading_warning") else ""
    if p["decision"] == "not_now":
        s = pre + "Not right now. " + " ".join(p["reasons"])
        if p.get("eta_months_for_emergency_gate"):
            s += f" At your current pace you could reach the 3-month emergency gate in about {p['eta_months_for_emergency_gate']} months."
        if p["interim_amount"]:
            s += f" Meanwhile, put about {inr(p['interim_amount'])} a month into a recurring deposit."
        return s
    parts = [f"{inr(b['amount'])} for {b['purpose'].lower()} ({b['bucket'].replace('_', ' ')})" for b in p["split"]]
    s = pre + f"Yes, you can invest up to {inr(p['amount'])} a month: " + "; ".join(parts) + "."
    if p.get("stocks_cap"):
        c = p["stocks_cap"]
        s += f" If you want direct stocks, keep it to {inr(c['min'])} to {inr(c['max'])} a month, only from surplus."
    return s + " Use platforms from the curated list shown with this answer."


def _purchase(p):
    e = p["emi"]
    head = f"{p['item'].capitalize()} costs {inr(p['price'])}. EMI: {inr(e['monthly'])} a month for {e['tenure_months']} months at {e['rate']:.0f}%, total {inr(e['total_cost'])} (extra {inr(e['extra_cost'])})."
    if p["decision"] in ("pay_full", "pay_full_from_fund"):
        return head + " Recommendation: pay in full. " + p["why"]
    if p["decision"] == "emi":
        return head + " Recommendation: take the EMI. " + p["why"]
    if p["decision"] == "need_balance":
        return head + " " + p["why"]
    s = head + " Recommendation: wait or choose a cheaper option. " + p["why"]
    if p.get("wait_months"):
        s += f" Saving your safe amount each month, you could buy it in about {p['wait_months']} months."
    return s


def _blueprint(p):
    ef = p["emergency_fund"]
    s = (f"Your starter picture: aim for an emergency fund of {inr(ef['target_3_months'])} (3 months) and then {inr(ef['target_6_months'])} (6 months). "
         f"Putting {inr(ef['monthly_contribution'])} a month there reaches 3 months in about {ef['months_to_3']} months. "
         f"Your own split: {p['spend_split']['fixed']:.0%} fixed, {p['spend_split']['flexible']:.0%} flexible, {p['spend_split']['saving']:.0%} saving "
         f"(a common reference is 50/30/20). A recurring deposit of {inr(p['recurring_deposit'])} a month is a good first habit.")
    if p["flexible_cap_suggestion"]:
        s += f" Try keeping flexible spending under {inr(p['flexible_cap_suggestion'])}."
    return s + " " + " ".join(p["protection"] + p["warnings"])


def _summary(p):
    m, h = p["metrics"], p["health"]
    s = (f"Health score {h['total']} out of 100. Income {inr(m['income'])}, spending {inr(m['total_spend'])}, "
         f"savings rate {m['savings_rate']:.0%}. Emergency fund covers {m['ef_months'] or 0:.1f} of {m['ef_target_months']} target months. "
         f"You can safely save about {inr(m['safe_to_save'])} next month.")
    if p.get("review") and p["review"].get("message"):
        s += " Last month's plan: " + p["review"]["message"]
    return s


# ---------------------------------------------------------------------------------------------
def _numbers_in(obj, out: set):
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(int(round(obj)))
        out.add(int(round(obj * 100)))                      # fractions shown as percentages
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _numbers_in(v, out)
    elif isinstance(obj, str):
        for n in re.findall(r"\d[\d,]*\.?\d*", obj):
            try:
                out.add(int(round(float(n.replace(",", "")))))
            except ValueError:
                pass


def numbers_subset(text: str, result: dict) -> bool:
    """True if every number in `text` (except tiny counting numbers) exists in `result`."""
    allowed: set = set()
    _numbers_in(result, allowed)
    for n in re.findall(r"\d[\d,]*\.?\d*", text):
        v = int(round(float(n.replace(",", ""))))
        if v > 12 and v not in allowed:
            return False
    return True
