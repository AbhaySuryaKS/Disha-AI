"""Agent 4, part 1: spots life events in the stored transactions. Events found this way are only PROPOSED:
nothing changes until the user says "yes, this happened"."""
from __future__ import annotations

import pandas as pd

from .. import config
from ..trust.scan import payee_key


def _ev(type_: str, date_: str, amount: float, category: str, note: str, key: str, detail: dict | None = None) -> dict:
    return {"type": type_, "event_date": date_, "amount": round(float(amount), 2), "category": category, "note": note,
            "dedupe_key": key, "detail": detail or {}}


def detect_events(tx: pd.DataFrame, known_salary: float, today: pd.Timestamp | None = None) -> list[dict]:
    if tx.empty:
        return []
    t = tx.copy()
    t["month"] = t["txn_date"].dt.to_period("M")
    out: list[dict] = []
    months = sorted(t["month"].unique())
    sal = t[t["category"] == "salary"].groupby("month")["credit"].sum()
    income = known_salary or (float(sal.mean()) if len(sal) else 0.0)

    # --- salary up / down (latest change only) --------------------------------------------------
    sal_months = [m for m in months if m in sal.index]
    if len(sal_months) >= 2:
        new, old, m_new = float(sal[sal_months[-1]]), float(sal[sal_months[-2]]), sal_months[-1]
        if old and abs(new - old) / old >= config.SALARY_CHANGE_PCT and abs(new - known_salary) > config.SALARY_KNOWN_TOLERANCE * known_salary:
            up = new > old
            out.append(_ev("salary_up" if up else "salary_down", f"{m_new}-01", new, "salary",
                           f"Salary credits went from {old:,.0f} to {new:,.0f}.", f"salary:{m_new}:{round(new)}",
                           {"old": old, "new": new}))

    # --- salary missing this month ----------------------------------------------------------------
    last = months[-1]
    last_day = int(t[t["month"] == last]["txn_date"].dt.day.max())
    if len(sal_months) >= 2 and last not in sal.index and last_day > config.INCOME_GAP_AFTER_DAY:
        out.append(_ev("income_gap", f"{last}-{last_day:02d}", 0.0, "salary",
                       f"No salary credit found in {last}, although earlier months had one.", f"gap:{last}"))

    # --- large one-off debits ----------------------------------------------------------------------
    floor = max(config.EVENT_BIG_ABS, config.EVENT_BIG_INCOME_SHARE * income)
    skip = config.FRAUD_SKIP_CATS | {"family_transfer"}
    for r in t[(t["debit"] >= floor) & (~t["category"].isin(skip))].itertuples():
        typ = "emergency" if r.category == "medical" else "large_expense"
        out.append(_ev(typ, r.txn_date.date().isoformat(), r.debit, r.category, f"{r.narration}", f"big:{r.txn_hash}",
                       {"narration": r.narration}))
    # --- medical spending adding up within a month ---------------------------------------------------
    med_floor = max(config.EVENT_MEDICAL_MONTH_ABS, config.EVENT_MEDICAL_INCOME_SHARE * income)
    for m, g in t[t["category"] == "medical"].groupby("month"):
        total = float(g["debit"].sum())
        if total >= med_floor and not any(e["type"] == "emergency" and e["event_date"].startswith(str(m)) for e in out):
            out.append(_ev("emergency", f"{m}-{int(g['txn_date'].dt.day.max()):02d}", total, "medical",
                           f"Medical spending of {total:,.0f} in {m}.", f"med:{m}"))

    # --- education / wedding / trips / big purchases by keyword --------------------------------------
    for typ, (words, floor_amt) in config.EVENT_KEYWORDS.items():
        for r in t[(t["debit"] >= floor_amt)].itertuples():
            low = f" {str(r.narration).lower()} "
            key = f"big:{r.txn_hash}"
            if any(w in low for w in words) and r.category not in skip:
                same = next((e for e in out if e["dedupe_key"] == key), None)
                if same:
                    same["type"] = typ                                    # the specific label beats "large_expense"
                else:
                    out.append(_ev(typ, r.txn_date.date().isoformat(), r.debit, r.category, f"{r.narration}", key, {"narration": r.narration}))

    # --- a new loan EMI appearing -------------------------------------------------------------------
    emi = t[(t["category"] == "loan_emi") & (t["debit"] > 0)].copy()
    if len(emi):
        emi["payee"] = emi["narration"].map(payee_key)
        first = emi.groupby("payee")["month"].min()
        for payee, m in first.items():
            if m != months[0] and len(months) >= 3:
                amt = float(emi[(emi["payee"] == payee) & (emi["month"] == m)]["debit"].iloc[0])
                out.append(_ev("new_loan", f"{m}-01", amt, "loan_emi", f"A new EMI of {amt:,.0f} ({payee}) started in {m}.", f"emi:{payee}:{m}",
                               {"payee": payee}))
    return out
