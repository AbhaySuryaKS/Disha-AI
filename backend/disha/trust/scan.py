"""Agent 3, part 2: looks through the user's stored transactions for patterns that deserve a "was this you?".

Alerts are suggestions, not accusations. Each has a stable key (txn_hash + kind), so re-scanning never duplicates.
"""
from __future__ import annotations

import re

import pandas as pd

from .. import config

STOP = {"upi", "neft", "imps", "nach", "pos", "ach", "ecom", "pay", "payment", "to", "by", "txn", "ref", "cr", "dr"}


def payee_key(narration: str) -> str:
    toks = [t for t in re.sub(r"[^a-z ]", " ", str(narration).lower()).split() if t not in STOP and len(t) > 1]
    return " ".join(toks[:3])


def _alert(r, kind: str, severity: str, why: str, extra: dict | None = None) -> dict:
    return {"txn_hash": r.txn_hash, "kind": kind, "severity": severity,
            "detail": {"date": r.txn_date.date().isoformat(), "narration": r.narration,
                       "debit": float(r.debit), "credit": float(r.credit), "why": why, **(extra or {})}}


def scan_transactions(tx: pd.DataFrame, income: float = 0.0) -> list[dict]:
    if tx.empty:
        return []
    tx = tx.sort_values(["txn_date", "id"] if "id" in tx else ["txn_date"]).reset_index(drop=True)
    deb = tx[tx["debit"] > 0]
    median = float(deb["debit"].median()) if len(deb) else 0.0
    big_floor = max(config.FRAUD_BIG_ABS, config.FRAUD_BIG_INCOME_SHARE * income)
    alerts: list[dict] = []
    seen_payees: set[str] = set()
    rows = list(tx.itertuples(index=False))

    for i, r in enumerate(rows):
        key = payee_key(r.narration)
        is_new = key not in seen_payees
        seen_payees.add(key)
        if r.debit > 0 and r.category not in config.FRAUD_SKIP_CATS:
            # 1 duplicate charge
            if r.debit >= config.FRAUD_DUP_MIN:
                for p in rows[max(0, i - 8):i]:
                    if (p.debit == r.debit and payee_key(p.narration) == key
                            and 0 <= (r.txn_date - p.txn_date).days <= config.FRAUD_DUP_DAYS):
                        alerts.append(_alert(r, "duplicate_charge", "medium",
                                             f"Same amount to the same payee within {config.FRAUD_DUP_DAYS} days. A double charge or a repeated scam payment?"))
                        break
            # 2 unusually large
            if r.category == "medical":
                pass                                              # hospital bills are handled as life events (Agent 4)
            elif r.debit > config.FRAUD_OUTLIER_MULT * median and r.debit >= big_floor:
                alerts.append(_alert(r, "unusual_amount", "medium" if r.debit < 2 * big_floor else "high",
                                     f"Much larger than your usual payments (your typical payment is about {median:,.0f})."))
            # 3 first-time payee, large
            elif is_new and r.debit >= big_floor:
                alerts.append(_alert(r, "new_payee_large", "medium", "A large payment to someone you have not paid before."))
            # 4 tiny test charge followed by a big one
            if r.debit <= config.FRAUD_TEST_SMALL:
                for n in rows[i + 1:i + 10]:
                    if n.debit >= config.FRAUD_TEST_BIG and (n.txn_date - r.txn_date).days <= 2 and payee_key(n.narration) == key:
                        alerts.append(_alert(n, "test_then_large", "high",
                                             "A tiny charge followed by a large one from the same payee is a card-testing pattern."))
                        break
            # 5 risky merchants (awareness only)
            low = f" {str(r.narration).lower()} "
            if any(w in low for w in config.RISKY_MERCHANT_WORDS):
                alerts.append(_alert(r, "risky_merchant", "low", "Payment to a gambling, forex or crypto-type merchant. Flagged for awareness only."))
        # 6 money in and straight out
        if r.credit >= config.FRAUD_PASS_THROUGH_MIN and r.category not in ("salary", "savings_transfer"):
            out = sum(n.debit for n in rows[i + 1:i + 12] if 0 <= (n.txn_date - r.txn_date).days <= 1)
            if out >= config.FRAUD_PASS_THROUGH_SHARE * r.credit:
                alerts.append(_alert(r, "pass_through", "high",
                                     "A large credit from an unknown source was moved out within a day. If someone asked you to do this, it may be a money-mule scam."))
    # 7 burst of debits in one day
    by_day = deb.groupby(deb["txn_date"].dt.date)
    for day, g in by_day:
        non_fixed = g[~g["category"].isin(config.FRAUD_SKIP_CATS)]
        if len(non_fixed) >= config.FRAUD_BURST_COUNT:
            last = next(r for r in rows if r.txn_hash == non_fixed.iloc[-1]["txn_hash"])
            alerts.append(_alert(last, "burst", "medium", f"{len(non_fixed)} separate payments on {day}."))
    return alerts


ACTIONS_NOT_ME = [
    "Call your bank's 24x7 helpline now and ask to block the card, UPI or net banking.",
    "Call 1930 (National Cyber Crime Helpline) or report at cybercrime.gov.in as early as possible; speed matters for freezing money.",
    "Change your net-banking and UPI PINs, and do not share any OTP with anyone who calls you.",
    "Keep screenshots of the messages, payment receipts and the transaction reference.",
]
