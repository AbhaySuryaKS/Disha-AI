"""Reads rupee amounts out of free text."""
from __future__ import annotations

import re


def parse_amounts(text: str) -> list[float]:
    """'₹50,000', '50000', '50k', '1.5 lakh' -> floats, in order of appearance."""
    out = []
    for m in re.finditer(r"(?:₹|rs\.?\s*|inr\s*)?(\d[\d,]*(?:\.\d+)?)\s*(k|lakh|lakhs|lac|l)?\b", text.lower()):
        raw, unit = m.group(1).replace(",", ""), m.group(2)
        if m.group(0).strip().endswith("%"):
            continue
        v = float(raw) * ({"k": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "l": 1e5}.get(unit, 1))
        out.append(v)
    return out
