"""Where the user really stands: money in the bank, emergency fund, investments, insurance, and what is still being paid.

Everything is read from the statements and the profile. Recurring EMIs and SIPs are followed month by month, so one
that stops appearing is treated as finished and drops out of every calculation."""
from __future__ import annotations

import pandas as pd

from .. import config
from ..trust.scan import payee_key

_KIND = {"loan_emi": "emi", "investment": "sip", "insurance": "insurance"}


def recurring_streams(tx: pd.DataFrame) -> list[dict]:
    if tx is None or tx.empty:
        return []
    t = tx[(tx["debit"] > 0) & (tx["category"].isin(list(_KIND)))].copy()
    if t.empty:
        return []
    all_months = sorted(tx["txn_date"].dt.strftime("%Y-%m").unique())
    latest = all_months[-1]
    t["ym"] = t["txn_date"].dt.strftime("%Y-%m")
    t["key"] = t["narration"].map(payee_key)
    out = []
    for (cat, key), g in t.groupby(["category", "key"]):
        months = sorted(g["ym"].unique())
        if len(months) < 2 and months[-1] != latest:
            continue
        last = g[g["ym"] == months[-1]]["debit"].sum()
        gap_months = [m for m in all_months if months[0] <= m <= months[-1] and m not in months]
        status = "active" if months[-1] == latest else "ended"
        if status == "active" and months[0] == latest and len(all_months) > 1:
            status = "new"
        out.append({"kind": _KIND[cat], "label": g["narration"].iloc[-1][:40], "amount": round(float(last), 2),
                    "first_month": months[0], "last_month": months[-1], "months_seen": len(months), "status": status,
                    "skipped_months": gap_months})
    return sorted(out, key=lambda s: (s["status"] == "ended", -s["amount"]))


def changes(tx: pd.DataFrame, streams: list[dict], income: float) -> list[dict]:
    """Facts about what changed in the latest statement month compared with the one before."""
    if tx is None or tx.empty:
        return []
    months = sorted(tx["txn_date"].dt.strftime("%Y-%m").unique())
    latest = months[-1]
    prev = months[-2] if len(months) > 1 else None
    out = []
    for s in streams:
        name = {"emi": "EMI", "sip": "SIP", "insurance": "Insurance premium"}[s["kind"]]
        if s["status"] == "ended" and prev and s["last_month"] == prev:
            out.append({"kind": "ended", "month": latest, "amount": s["amount"],
                        "text": f"{name} of ₹{s['amount']:,.0f} ({s['label']}) did not appear this month. DISHA now treats it as finished and has removed it from your commitments."})
        if s["status"] == "new":
            out.append({"kind": "started", "month": latest, "amount": s["amount"],
                        "text": f"New {name} of ₹{s['amount']:,.0f} ({s['label']}) started this month and is now counted."})
    cur = tx[tx["txn_date"].dt.strftime("%Y-%m") == latest]
    floor = max(config.FRAUD_BIG_ABS, 0.5 * income)
    skip = set(config.FRAUD_SKIP_CATS) | {"rent", "loan_emi", "investment"}
    for r in cur[(cur["debit"] >= floor) & (~cur["category"].isin(skip))].itertuples():
        out.append({"kind": "large_spend", "month": latest, "amount": float(r.debit),
                    "text": f"Large payment of ₹{r.debit:,.0f} on {r.txn_date.date().isoformat()}: {r.narration[:50]}."})
    bal = tx.dropna(subset=["balance"])
    if prev and not bal.empty:
        end_prev = bal[bal["txn_date"].dt.strftime("%Y-%m") == prev]
        end_cur = bal[bal["txn_date"].dt.strftime("%Y-%m") == latest]
        if len(end_prev) and len(end_cur):
            a, b = float(end_prev.iloc[-1]["balance"]), float(end_cur.iloc[-1]["balance"])
            if a > 0 and b < 0.7 * a:
                out.append({"kind": "balance_drop", "month": latest, "amount": a - b,
                            "text": f"Your bank balance fell from ₹{a:,.0f} to ₹{b:,.0f} over the month."})
    return out


def position(m: dict, form: dict, tx: pd.DataFrame | None = None) -> dict:
    bal = m.get("latest_balance")
    ef = float(form.get("emergency_fund", {}).get("amount") or 0) if form.get("emergency_fund", {}).get("has_fund") else 0.0
    held = form.get("emergency_fund", {}).get("held_in", "")
    invs = form.get("investments") or []
    invested = sum(float(i.get("current_value") or 0) for i in invs)
    inv_missing = [i for i in invs if i.get("current_value") is None]
    pols = form.get("insurance") or []
    lean = m["committed"]
    if bal is None:
        liquid = ef or None
    else:
        liquid = bal if (held == "savings" or not ef) else bal + ef
    cover = round(liquid / lean, 1) if (liquid is not None and lean) else None
    shock = 2 * m["income"]
    absorb = max(0.0, (liquid or 0) - 3 * lean) if liquid is not None else None
    missing = []
    if bal is None:
        missing.append("a bank statement with a balance")
    if form.get("emergency_fund", {}).get("has_fund") and not ef:
        missing.append("how much emergency fund you hold")
    if inv_missing:
        missing.append("the current value of your " + ", ".join(sorted({i["instrument"].upper() for i in inv_missing})))
    if not pols and not form.get("no_insurance"):
        missing.append("your insurance policies (or confirm you have none)")
    score_ready = not missing
    status = lambda x: None if x is None else "comfortable" if x >= 6 else "adequate" if x >= 3 else "thin"
    return {
        "bank_balance": bal, "emergency_fund": ef, "emergency_held_in": held, "invested_value": round(invested, 2),
        "invested_known": not inv_missing, "liquid": None if liquid is None else round(liquid, 2),
        "insurance": [{"type": p["type"], "cover": p.get("cover_amount"), "premium": p["premium"], "frequency": p.get("frequency")} for p in pols],
        "net_assets": None if liquid is None else round(liquid + invested + (ef if held == "savings" else 0) * 0, 2),
        "cover_months": cover,
        "scenarios": [
            {"key": "income_stops", "title": "If your income stopped", "months": cover, "status": status(cover),
             "basis": lean, "note": "months you can pay rent, bills, family support and EMIs from money you can reach quickly"},
            {"key": "sudden_bill", "title": f"If a sudden bill of ₹{shock:,.0f} hit", "shock": round(shock),
             "absorbable": None if absorb is None else round(absorb), "ok": None if absorb is None else absorb >= shock,
             "left_months": None if liquid is None or not lean else round(max(0.0, liquid - shock) / lean, 1),
             "note": "paid from your own money while still keeping 3 months of commitments running"},
        ],
        "score_ready": bool(score_ready), "missing": missing,
    }
