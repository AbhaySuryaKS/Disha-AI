from __future__ import annotations

from ..wellness.writer import inr

HEAD = {"likely_scam": "This looks like a scam. Please do not pay or share anything.",
        "high_risk": "This is high risk. I would not put money into it.",
        "caution": "I found some warning signs, so be careful.",
        "no_red_flags_found": "I found no red flags in what you told me. That does not prove it is safe, so verify it before paying."}


def render_trust(p: dict) -> str:
    s = HEAD[p["verdict"]] + f" (risk score {p['risk_score']} out of 100)"
    if p["flags"]:
        s += "\n\nWhy:\n" + "\n".join(f"- {f['text']}" for f in p["flags"] if f["text"])
    if p.get("crypto_note"):
        s += "\n\n" + p["crypto_note"]
    if p.get("speculative_cap") is not None and p["speculative_cap_reason"]:
        s += "\n\nIf you still want to try something speculative: " + p["speculative_cap_reason"]
    if p["how_to_verify"]:
        s += "\n\nHow to check it yourself:\n" + "\n".join(f"- {h}" for h in p["how_to_verify"])
    if p["evidence"]:
        s += "\n\nWhat I found online:\n" + "\n".join(f"- {e.get('title')}: {e.get('snippet', '')}" for e in p["evidence"])
    if p["alternatives"]:
        s += "\n\nAuthorised places for a similar goal (verify before use):\n" + "\n".join(
            f"- {a['name']} ({a['regulator']})" + (f", checked on {a['verified_on']}" if a.get("verified_on") else "") for a in p["alternatives"])
    if p["verdict"] in ("likely_scam", "high_risk"):
        s += "\n\nIf you already paid or shared an OTP: call 1930 and report at cybercrime.gov.in immediately."
    return s


def render_scan(p: dict) -> str:
    if not p["open"]:
        return "I looked through your transactions and found nothing that needs a second look."
    b = p["by_severity"]
    s = f"I found {p['open']} payment(s) worth a second look ({b['high']} high, {b['medium']} medium, {b['low']} low). Please confirm each: was this you?"
    for a in p["alerts"][:5]:
        d = a["detail"]
        s += f"\n- {d['date']}: {d['narration']} ({inr(d['debit'] or d['credit'])}). {d['why']}"
    return s


from ..wellness.writer import RENDERERS  # noqa: E402

RENDERERS["trust"] = render_trust
RENDERERS["fraud_scan"] = render_scan
