from __future__ import annotations

import hashlib
import json
import logging

from . import openai_client
from .openai_client import AdvisorUnavailable
from .wellness.writer import numbers_subset

log = logging.getLogger("disha.narrator")

SYSTEM = """You are DISHA, an accountable personal chartered accountant for one person in India. You write short messages about THEIR money.
Rules:
- Use only the facts provided. Never invent or estimate a rupee figure, date or percentage that is not in the facts. You may add or subtract provided numbers only if you also state them.
- Be candid. If the facts show a problem, a miss, or that something is not affordable, say so plainly in the first sentence. Do not cheerlead, do not soften a "no", do not praise what is not good.
- Be specific to this person: name the actual categories, amounts and months in the facts, and what to do next.
- Plain words, no jargon, no markdown headings. Rupee amounts in Indian grouping with the rupee sign."""


def _key(kind, facts, instruction):
    return hashlib.sha256(json.dumps([kind, facts, instruction], sort_keys=True, default=str).encode()).hexdigest()[:32]


def _context(repo, uid):
    try:
        from .wellness.context import compute_metrics, load_context
        ctx = load_context(repo, uid)
        if ctx is None:
            return {}
        m = compute_metrics(ctx)
        keep = ("income", "total_spend", "savings_rate", "free_cash_flow", "safe_to_save", "emi_total", "emi_ratio", "emergency_fund",
                "ef_months", "ef_target_months", "ef_gap", "liquid", "latest_balance", "cover_months")
        return {k: m.get(k) for k in keep}
    except Exception:
        return {}


def narrate(repo, uid, kind, facts, instruction, fallback, max_words=80, as_json=False):
    key = _key(kind, facts, instruction)
    cached = repo.get_narration(uid, kind, key)
    if cached is not None:
        return json.loads(cached) if as_json else cached
    if not openai_client.available():
        return fallback
    payload = {"facts": facts, "person": _context(repo, uid)}
    ask = f"{instruction}\nFACTS: {json.dumps(payload, default=str)[:9000]}"
    if as_json:
        ask += "\nReturn only a JSON object."
    else:
        ask += f"\nMaximum {max_words} words."
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": ask}]
    for attempt in range(2):
        try:
            text = (openai_client.chat(msgs, json_mode=as_json, temperature=0.2, timeout=45).get("content") or "").strip()
        except AdvisorUnavailable as e:
            log.warning("narration skipped: %s", e)
            return fallback
        try:
            parsed = json.loads(text) if as_json else None
        except ValueError:
            parsed = None
            if as_json:
                continue
        if numbers_subset(text, payload):
            repo.save_narration(uid, kind, key, text)
            return parsed if as_json else text
        msgs += [{"role": "assistant", "content": text},
                 {"role": "user", "content": "That used a number that is not in the facts. Rewrite using only numbers from the facts."}]
    return fallback
