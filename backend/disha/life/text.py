"""Agent 4, part 2: understands life events the user TELLS us ("I'm getting married in March")."""
from __future__ import annotations

import re
from datetime import date

from ..wellness.intent import parse_amounts

PATTERNS = [  # (type, regex)
    ("job_loss", r"\b(lost (my )?job|laid off|layoffs?|got fired|terminated|jobless|unemployed|resigned|quit my job|salary (stopped|not credited|is delayed))\b"),
    ("salary_down", r"\b(pay cut|salary (cut|reduced|reduction|decreased?|dropped)|reduced (my )?salary)\b"),
    ("marriage", r"\b(getting married|my wedding|marriage|got engaged|engaged)\b"),
    ("baby", r"\b(baby|pregnan\w*|expecting a child|newborn|having a child)\b"),
    ("house", r"\b(buy(ing)? (a )?(house|flat|apartment|home|property)|home loan|down ?payment|booking a flat)\b"),
    ("education", r"\b(masters|mba|ms abroad|higher studies|college fees?|admission fees?|studying abroad)\b"),
    ("relocation", r"\b(moving to|relocat\w+|shifting to|new city|transferred to)\b"),
]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
GOAL_TYPES = {"marriage", "baby", "house", "education"}
QUESTIONS = {
    "goal": "Roughly how much do you expect this to cost, and when (for example '5 lakh by March')?",
    "new_rent": "What will your new monthly rent be?",
    "new_salary": "What is your new monthly salary?",
}


def classify_event(message: str) -> str | None:
    low = message.lower()
    for name, pat in PATTERNS:
        if re.search(pat, low):
            return name
    return None


def months_until(message: str, today: date) -> int | None:
    low = message.lower()
    m = re.search(r"(?:in|within|after)\s+(\d+)\s*(months?|years?|yrs?)", low)
    if m:
        n = int(m.group(1))
        return n * 12 if m.group(2).startswith(("y")) else n
    if "next year" in low:
        return 12
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*(\d{4})?", low)
    if m:
        mo = MONTHS[m.group(1)]
        yr = int(m.group(2)) if m.group(2) else (today.year if mo > today.month else today.year + 1)
        n = (yr - today.year) * 12 + (mo - today.month)
        return n if n > 0 else None
    return None


def extract(message: str, today: date | None = None) -> dict:
    today = today or date.today()
    kind = classify_event(message)
    low = message.lower()
    stripped = re.sub(r"\d+\s*(months?|years?|yrs?)|\b(19|20)\d{2}\b", " ", low)
    amounts = parse_amounts(stripped)
    return {"kind": kind, "amount": amounts[0] if amounts else None, "months": months_until(message, today), "text": message[:200]}
