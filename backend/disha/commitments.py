"""Dated money commitments (loans, EMIs, insurance, FDs, emergency fund): what is paid, what is left, what has ended.

Assumption stated to the user: one instalment or premium per month, the first one a month after the start month.
Everything is computed from the start month, so the figures move on their own as months pass.
"""
from __future__ import annotations

import copy
import math
from datetime import date


def _ym(s) -> tuple[int, int] | None:
    try:
        y, m = str(s)[:7].split("-")
        return int(y), int(m)
    except (ValueError, AttributeError):
        return None


def months_between(start: str, today: date) -> int:
    a = _ym(start)
    return max((today.year - a[0]) * 12 + today.month - a[1], 0) if a else 0


def add_months(start: str, n: int) -> str:
    y, m = _ym(start)
    k = y * 12 + m - 1 + n
    return f"{k // 12:04d}-{k % 12 + 1:02d}"


def _num(v, d=0.0) -> float:
    try:
        return float(v) if v not in (None, "") else d
    except (TypeError, ValueError):
        return d


def loan_math(loan: dict, today: date) -> dict | None:
    """kind 'loan': interest on the balance that is left (reducing). kind 'emi': flat simple interest on the full amount."""
    p, r, n, st = _num(loan.get("principal")), _num(loan.get("interest_rate")), int(_num(loan.get("tenure_months"))), loan.get("started_on")
    if p <= 0 or n <= 0 or not _ym(st):
        return None
    flat = loan.get("kind") == "emi"
    i = r / 1200
    if flat:
        total = p * (1 + r / 100 * n / 12)
        emi = total / n
    else:
        emi = p / n if i == 0 else p * i * (1 + i) ** n / ((1 + i) ** n - 1)
    given = _num(loan.get("emi"))
    if given > 0:
        emi = given
    k_calc = min(months_between(st, today), n)
    k = min(int(_num(loan.get("instalments_paid"), k_calc)), n) if loan.get("instalments_paid") not in (None, "") else k_calc
    paid = emi * k
    if flat:
        total = emi * n
        outstanding = max(total - paid, 0.0)
        interest_paid = max(paid - p * k / n, 0.0)
    else:
        bal = p * (1 + i) ** k - (emi * ((1 + i) ** k - 1) / i if i else emi * k)
        outstanding = max(bal, 0.0)
        interest_paid = max(paid - (p - outstanding), 0.0)
        total = emi * n
    left = n - k
    return {"emi": round(emi), "instalments_total": n, "instalments_paid": k, "instalments_assumed": k_calc, "paid_amount": round(paid),
            "interest_paid": round(interest_paid), "outstanding": round(outstanding), "months_left": left,
            "total_payable": round(total), "ends_on": add_months(st, n), "ended": left <= 0, "kind": "emi" if flat else "loan",
            "basis": "flat simple interest on the full amount" if flat else "interest on the balance still owed"}


def insurance_math(pol: dict, today: date) -> dict | None:
    st = pol.get("started_on")
    if not _ym(st):
        return None
    step = {"monthly": 1, "quarterly": 3, "yearly": 12}.get(pol.get("frequency", "yearly"), 12)
    elapsed = months_between(st, today)
    term = int(_num(pol.get("term_years")) * 12)
    ended = bool(term) and elapsed >= term
    counted = min(elapsed, term) if term else elapsed
    payments = counted // step + 1
    if term:
        payments = min(payments, math.ceil(term / step))
    return {"payments_made": payments, "premium_paid": round(payments * _num(pol.get("premium"))), "ended": ended,
            "ends_on": add_months(st, term) if term else None}


def fd_math(inv: dict, today: date) -> dict | None:
    p, r, n, st = _num(inv.get("principal")), _num(inv.get("interest_rate")), int(_num(inv.get("tenure_months"))), inv.get("started_on")
    if p <= 0 or n <= 0 or not _ym(st):
        return None
    k = min(months_between(st, today), n)
    value = p * (1 + r / 400) ** (4 * k / 12)
    return {"current_value": round(value), "matures_on": add_months(st, n), "maturity_value": round(p * (1 + r / 400) ** (4 * n / 12)),
            "ended": k >= n}


def enrich(form: dict, today: date) -> dict:
    """The form as it stands today: finished loans stop costing EMI, ended policies drop out, balances are recomputed."""
    f = copy.deepcopy(form)
    ef = f.get("emergency_fund") or {}
    if ef.get("has_fund") and _num(ef.get("per_month")) > 0 and _ym(ef.get("started_on")):
        ef["amount"] = _num(ef["per_month"]) * (months_between(ef["started_on"], today) + 1)
    for l in f.get("loans", []):
        m = loan_math(l, today)
        if m:
            l.update({"emi": 0 if m["ended"] else m["emi"], "outstanding": m["outstanding"], "months_left": m["months_left"], "ended": m["ended"]})
    f["insurance"] = [p for p in f.get("insurance", []) if not (insurance_math(p, today) or {}).get("ended")]
    for inv in f.get("investments", []):
        m = fd_math(inv, today) if inv.get("instrument") == "fd" else None
        if m:
            inv["current_value"] = m["current_value"]
            if m["ended"]:
                inv["amount_monthly"] = 0
    return f


def tracker(form: dict, today: date) -> list[dict]:
    out = []
    ef = form.get("emergency_fund") or {}
    if ef.get("has_fund"):
        out.append({"kind": "emergency_fund", "name": "Emergency fund", "started_on": ef.get("started_on"), "status": "active",
                    "amount": _num(enrich({"emergency_fund": ef}, today)["emergency_fund"].get("amount")), "monthly": _num(ef.get("per_month")) or None, "months_running": months_between(ef["started_on"], today) if _ym(ef.get("started_on")) else None})
    for l in form.get("loans", []):
        m = loan_math(l, today)
        out.append({"kind": l.get("kind", "loan"), "name": l.get("type") or "Loan", "started_on": l.get("started_on"), "confirmed": bool(l.get("confirmed")),
                    "status": "ended" if m and m["ended"] else "active", **(m or {"emi": _num(l.get("emi")), "outstanding": _num(l.get("outstanding")),
                                                                                  "months_left": l.get("months_left")})})
    for p in form.get("insurance", []):
        m = insurance_math(p, today)
        out.append({"kind": "insurance", "name": p.get("type", "policy").replace("_", " "), "started_on": p.get("started_on"), "premium": _num(p.get("premium")),
                    "frequency": p.get("frequency"), "cover": p.get("cover_amount"), "status": "ended" if m and m["ended"] else "active", **(m or {})})
    for v in form.get("investments", []):
        m = fd_math(v, today) if v.get("instrument") == "fd" else None
        out.append({"kind": "investment", "name": v.get("instrument", "investment").replace("_", " "), "platform": v.get("platform"), "started_on": v.get("started_on"),
                    "monthly": _num(v.get("amount_monthly")), "current_value": v.get("current_value"), "status": "ended" if m and m["ended"] else "active", **(m or {})})
    return out
