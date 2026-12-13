"""Synthetic bank statements for demos and tests (no real data needed)."""
from __future__ import annotations

import random
from pathlib import Path

import pandas as pd


def _month_rows(year: int, month: int, rng: random.Random, salary: float, ov: dict | None = None) -> list[tuple]:
    """(day, narration, debit, credit) for one month."""
    rows = [(1, "NEFT-ACME TECH PVT LTD-SALARY", 0, salary),
            (5, "UPI-LANDLORD RENT", 15000, 0),
            (6, "NACH-SIP MUTUAL FUND", 3000, 0),
            (7, "EMI-BAJAJ FINSERV LOAN", 4500, 0),
            (8, "UPI-MOM FAMILY", 5000, 0),
            (10, "BESCOM ELECTRICITY BILL", 1100, 0),
            (11, "AIRTEL BROADBAND", 800, 0)]
    for d in (3, 12, 20, 27):
        rows.append((d, rng.choice(["BIGBASKET", "DMART", "BLINKIT"]) + " GROCERY", rng.randint(1200, 1800), 0))
    for d in rng.sample(range(2, 28), 9):                      # ~7,200 of delivery food
        rows.append((d, rng.choice(["SWIGGY", "ZOMATO"]) + " ORDER", rng.randint(650, 950), 0))
    rows += [(15, "BOOKMYSHOW", 900, 0), (16, "NETFLIX", 649, 0), (22, "AMAZON PAY SHOPPING", rng.randint(3000, 4500), 0)]
    ov = ov or {}
    if ov.get("no_emi"):
        rows = [r for r in rows if "EMI-" not in r[1]]
    if ov.get("no_sip"):
        rows = [r for r in rows if "SIP" not in r[1]]
    scale = ov.get("food_scale", 1.0)                          # >1 simulates overspending on outside food
    if scale != 1.0:
        rows = [(d, n, round(db * scale) if ("SWIGGY" in n or "ZOMATO" in n) else db, cr) for d, n, db, cr in rows]
    fs = ov.get("flex_scale", 1.0)                             # < 1 simulates keeping personal spending low
    if fs != 1.0:
        rows = [(d, n, round(db * fs) if any(k in n for k in ("SWIGGY", "ZOMATO", "BOOKMYSHOW", "NETFLIX", "AMAZON")) else db, cr) for d, n, db, cr in rows]
    if ov.get("ef_transfer"):
        rows.append((28, "UPI-SAVINGS TRANSFER EMERGENCY FUND", ov["ef_transfer"], 0))
    for day, narr, amt in ov.get("extra", []):
        rows.append((day, narr, amt, 0))
    if ov.get("until_day"):
        rows = [r for r in rows if r[0] <= ov["until_day"]]
    return rows


def make_statements(out_dir: str | Path, months: list[tuple[int, int]], skip: list[tuple[int, int]] | None = None,
                    salary: float = 60000, opening_balance: float = 40000, seed: int = 7,
                    overrides: dict | None = None) -> dict[tuple[int, int], Path]:
    """Build ONE continuous timeline (so balances are consistent), then write one CSV per month.
    Months listed in `skip` are part of the timeline but are NOT written (simulates a missing statement)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    balance, paths = opening_balance, {}
    for (y, m) in months:
        recs = []
        for day, narr, debit, credit in sorted(_month_rows(y, m, rng, salary, (overrides or {}).get((y, m))), key=lambda r: r[0]):
            balance += credit - debit
            recs.append({"Txn Date": f"{day:02d}-{m:02d}-{y}", "Description": narr,
                         "Debit": debit or "", "Credit": credit or "", "Balance": f"{balance:.2f}"})
        if (y, m) in (skip or []):
            continue
        p = out / f"statement_{y}_{m:02d}.csv"
        pd.DataFrame(recs).to_csv(p, index=False)
        paths[(y, m)] = p
    return paths


def demo_form(user_id: str = "abhay") -> dict:
    return {
        "name": "Abhay", "city": "Bengaluru", "employment_type": "salaried",
        "earning_start_date": "2024-06-01", "supports_family": True, "dependants": 2,
        "monthly_salary": 60000,
        "expenses": [                                           # key-value pairs typed by the user
            {"label": "rent", "amount_monthly": 15000},
            {"label": "grocery", "amount_monthly": 6000},
            {"label": "outside food", "amount_monthly": 3000},
            {"label": "movies", "amount_monthly": 2000},
            {"label": "party", "amount_monthly": 1500},
            {"label": "internet and bills", "amount_monthly": 1900},
            {"label": "shopping", "amount_monthly": 4000},
            {"label": "pet care", "amount_monthly": 1200},     # unknown label -> asks to confirm
        ],
        "invests": True,
        "investments": [{"instrument": "sip", "platform": "Groww", "amount_monthly": 3000}],
        "emergency_fund": {"has_fund": True, "amount": 30000, "held_in": "fd"},
        "insurance": [
            {"type": "health", "premium": 12000, "frequency": "yearly", "paid_via": "self"},
            {"type": "parents_health", "premium": 800, "frequency": "monthly", "paid_via": "salary_deduction"},
            {"type": "vehicle", "premium": 6000, "frequency": "yearly", "paid_via": "both"},
        ],
        "loans": [{"type": "phone loan", "emi": 4500, "outstanding": 18000, "months_left": 4}],
        "goals": [{"name": "laptop", "target_amount": 80000, "deadline": "2027-03-31"}],
    }
