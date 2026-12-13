"""Dated edits to the savings, insurance and loan figures in the profile. A change takes effect from its date, can be
scheduled for a later date, and can be undone (restoring the earlier figures)."""
from __future__ import annotations

import uuid
from datetime import date

FIELDS = {"emergency_fund": {"amount", "per_month", "held_in", "started_on"},
          "investments": {"amount_monthly", "current_value", "platform"},
          "insurance": {"premium", "frequency", "cover_amount"},
          "loans": {"emi", "interest_rate"}}
NUMERIC = {"amount", "per_month", "amount_monthly", "current_value", "premium", "cover_amount", "emi", "interest_rate"}


def _item(form: dict, section: str, index: int | None):
    if section == "emergency_fund":
        return form.setdefault("emergency_fund", {})
    rows = form.get(section, [])
    if index is None or not 0 <= index < len(rows):
        raise ValueError("That item does not exist in your profile.")
    return rows[index]


def _label(form: dict, section: str, index: int | None) -> str:
    it = _item(form, section, index)
    return "Emergency fund" if section == "emergency_fund" else str(it.get("type") or it.get("instrument") or section).replace("_", " ")


def add_edit(repo, uid: str, section: str, index: int | None, changes: dict, effective_from: str, today: date | None = None) -> dict:
    today = today or date.today()
    if section not in FIELDS:
        raise ValueError("That part of the profile cannot be edited here.")
    bad = set(changes) - FIELDS[section]
    if bad or not changes:
        raise ValueError(f"Editable here: {', '.join(sorted(FIELDS[section]))}.")
    for k in changes:
        if k in NUMERIC:
            changes[k] = float(changes[k])
            if changes[k] < 0:
                raise ValueError(f"{k} cannot be negative.")
    form = repo.get_form(uid)
    if not form:
        raise ValueError("Complete your profile first.")
    item = _item(form, section, index)
    edit = {"id": uuid.uuid4().hex[:8], "section": section, "index": index, "label": _label(form, section, index), "changes": changes,
            "previous": {k: item.get(k) for k in changes}, "effective_from": effective_from[:10], "status": "scheduled",
            "created_at": today.isoformat()}
    prefs = repo.get_prefs(uid)
    prefs.setdefault("edits", []).append(edit)
    repo.put_prefs(uid, prefs)
    repo.audit(uid, "profile", "edit_added", {k: v for k, v in edit.items() if k != "id"})
    apply_due(repo, uid, today)
    return next(e for e in repo.get_prefs(uid)["edits"] if e["id"] == edit["id"])


def apply_due(repo, uid: str, today: date | None = None) -> None:
    today = (today or date.today()).isoformat()
    prefs = repo.get_prefs(uid)
    due = [e for e in prefs.get("edits", []) if e["status"] == "scheduled" and e["effective_from"] <= today]
    if not due:
        return
    form = repo.get_form(uid)
    for e in sorted(due, key=lambda x: x["effective_from"]):
        _item(form, e["section"], e["index"]).update(e["changes"])
        e["status"] = "applied"
    repo.update_form_json(uid, form)
    repo.put_prefs(uid, prefs)
    for e in due:
        repo.audit(uid, "profile", "edit_applied", {"edit": e["id"], "section": e["section"], "from": e["effective_from"]})


def cancel_edit(repo, uid: str, edit_id: str) -> dict:
    prefs = repo.get_prefs(uid)
    e = next((x for x in prefs.get("edits", []) if x["id"] == edit_id), None)
    if not e or e["status"] not in ("scheduled", "applied"):
        raise ValueError("This change is not active.")
    if e["status"] == "applied":
        form = repo.get_form(uid)
        _item(form, e["section"], e["index"]).update(e["previous"])
        repo.update_form_json(uid, form)
    e["status"] = "undone" if e["status"] == "applied" else "cancelled"
    repo.put_prefs(uid, prefs)
    repo.audit(uid, "profile", f"edit_{e['status']}", {"edit": edit_id, "section": e["section"]})
    return e
