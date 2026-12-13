import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from datetime import date

import pytest

from disha import config
from disha.agents import LifeAgent, TrustAgent
from disha.synthetic import make_statements
from disha.wellness.actions import apply_plan
from disha.wellness.context import compute_metrics, health_score, load_context
from tests.test_wellness import UID, env, add_month  # noqa: F401


def scripted(*replies):
    q = list(replies)

    def fake(messages, tools):
        r = q.pop(0)
        if isinstance(r, str):
            return {"role": "assistant", "content": r}
        name, args = r
        return {"role": "assistant", "content": None, "tool_calls": [{"id": f"c{len(q)}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    return fake


def test_position_and_score_gate(env):
    m = compute_metrics(load_context(env["repo"], UID))
    pos = m["position"]
    assert pos["bank_balance"] is not None and pos["liquid"] >= pos["bank_balance"]
    assert [s["key"] for s in pos["scenarios"]] == ["income_stops", "sudden_bill"]
    assert pos["scenarios"][0]["months"] == pos["cover_months"] == m["cover_months"]
    assert pos["scenarios"][1]["shock"] == 2 * m["income"]
    h = health_score(m)
    assert h["ready"] is False and any("SIP" in x for x in h["missing"])


def test_score_ready_once_values_are_given(env):
    repo = env["repo"]
    form = repo.get_form(UID)
    form["investments"][0]["current_value"] = 90000
    repo.update_form_json(UID, form)
    m = compute_metrics(load_context(repo, UID))
    assert m["position"]["invested_value"] == 90000 and m["position"]["invested_known"] is True
    assert health_score(m)["ready"] is True


def test_emi_and_sip_that_stop_drop_out(env):
    before = compute_metrics(load_context(env["repo"], UID))
    assert before["emi_total"] == 4500 and before["invest_monthly"] == 3000
    d = env["tmp"] / "stop"
    paths = make_statements(d, [(2026, 7), (2026, 8), (2026, 9), (2026, 10)], overrides={(2026, 10): {"no_emi": True, "no_sip": True}})
    from disha.ingestion import file_sha256, parse_statement
    p = paths[(2026, 10)]
    env["repo"].add_statement(UID, p.name, file_sha256(p), parse_statement(p))
    after = compute_metrics(load_context(env["repo"], UID))
    assert after["emi_total"] == 0 and after["invest_monthly"] == 0
    kinds = {c["kind"] for c in after["changes"]}
    assert "ended" in kinds
    assert {s["kind"]: s["status"] for s in after["streams"] if s["kind"] in ("emi", "sip")} == {"emi": "ended", "sip": "ended"}


def research(prompt):
    return {"text": "Registered with SEBI as an investment adviser. {\"registered\": true, \"founded_year\": 2010, \"regulator_warning\": false, \"no_record\": false}",
            "sources": [{"title": "SEBI", "url": "https://sebi.gov.in"}], "queries": []}


def test_trust_blocks_new_and_unverified_and_allows_genuine(env):
    repo = env["repo"]
    base = dict(organisation="X", amount=5000, frequency="monthly", promised_annual_return_pct=12, guaranteed=False, tenure_months=24)
    t = TrustAgent(repo, chat=scripted(
        ("research_organisation", {"name": "X Capital"}),
        ("assess_offer", {**base, "registered": True, "founded_year": date.today().year - 1, "regulator_warning": False, "no_record": False}),
        "Do not proceed."), search=research)
    out = t.ask(UID, "Org X Capital says 12% a year, 5000 monthly")
    assert out["answer"] == "Do not proceed." and {"research", "verdict"} <= {c["type"] for c in out["cards"]}
    assert [c for c in out["cards"] if c["type"] == "verdict"][0]["verdict"] == "blocked"
    for case, expect in [({"registered": None, "founded_year": 2010}, "not_verified"),
                         ({"registered": True, "founded_year": 2010, "guaranteed": True}, "blocked"),
                         ({"registered": True, "founded_year": 2010, "amount": 900000}, "reduce"),
                         ({"registered": True, "founded_year": 2010, "amount": 2000}, "can_consider")]:
        o = TrustAgent(repo, chat=scripted(("assess_offer", {**base, "regulator_warning": False, "no_record": False, **case}), "ok"), search=research).ask(UID, "x")
        assert [c for c in o["cards"] if c["type"] == "verdict"][0]["verdict"] == expect, case
    assert repo.list_trust_checks(UID) and any(a["agent"] == "trust" for a in repo.list_audit(UID))
    assert repo.list_chat(UID, 10, "trust") and not any(m["intent"] == "trust" for m in repo.list_chat(UID, 50))


def test_trust_scan_tool(env):
    o = TrustAgent(env["repo"], chat=scripted(("scan_statement", {}), "Here is what I found."), search=research).ask(UID, "any suspicious payments?")
    assert o["cards"][0]["type"] == "scan"


def test_life_plan_asks_then_plans_and_approval_changes_the_data(env):
    repo = env["repo"]
    ask = LifeAgent(repo, chat=scripted(("plan_life_event", {"title": "Sister's wedding", "timing": "future", "one_time_cost": 300000}), "When is it?")).ask(UID, "my sister is getting married")
    assert ask["plan_id"] is None
    la = LifeAgent(repo, chat=scripted(
        ("plan_life_event", {"title": "Sister's wedding", "timing": "future", "event_date": "2027-12-01", "one_time_cost": 300000,
                             "monthly_cost_change": 2500, "income_change_monthly": 0}), "Here is the plan."))
    o = la.ask(UID, "wedding in Dec 2027, about 3 lakh, family costs go up 2500 a month")
    assert o["plan_id"] and o["result"]["decision"] in ("plan", "stretch", "not_feasible")
    before = compute_metrics(load_context(repo, UID))
    out = apply_plan(repo, o["plan_id"])
    assert "goal" in out["applied"] and "new monthly cost" in out["applied"]
    assert repo.list_goals(UID)[0]["name"] == "Sister's wedding"
    after = compute_metrics(load_context(repo, UID))
    assert after["fixed_total"] == before["fixed_total"] + 2500
    assert repo.get_active_monthly_plan(UID, o["result"]["monthly_plan_proposal"]["month"])


def test_life_past_event_rebuilds_the_cushion(env):
    o = LifeAgent(env["repo"], chat=scripted(("plan_life_event", {"title": "Hospital bill", "timing": "past", "already_paid": 60000, "paid_from": "credit_card"}), "ok")).ask(UID, "x")
    n = o["result"]["numbers"]
    assert n["amount_to_cover"] == 60000 and n["months"] == 6 and n["monthly_needed"] == 10000


def test_agents_speak_first_once(env):
    repo = env["repo"]
    a = TrustAgent(repo, chat=scripted("What is the issue?"))
    assert a.opening(UID)["answer"] == "What is the issue?"
    assert a.opening(UID) is None
    assert [m["role"] for m in repo.list_chat(UID, 10, "trust")] == ["assistant"]


def test_plan_cannot_be_accepted_twice():
    from fastapi.testclient import TestClient
    from disha.api import create_router
    from fastapi import FastAPI
    from disha.db import Repo
    repo = Repo(":memory:")
    app = FastAPI(); app.include_router(create_router(repo))
    c = TestClient(app)
    pid = repo.add_plan("u1", "goal_event", {}, {"name": "x", "numbers": {"target": 1000}}, "proposed")
    assert c.post(f"/plans/{pid}/accept", json={}).status_code == 200
    assert c.post(f"/plans/{pid}/accept", json={}).status_code == 409
    assert c.post(f"/plans/{pid}/decline").status_code == 409


def _app_repo():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from disha.api import create_router
    from disha.db import Repo
    from disha.synthetic import demo_form
    repo = Repo(":memory:")
    app = FastAPI(); app.include_router(create_router(repo))
    repo.save_profile("u1", demo_form("u1"), [])
    return repo, TestClient(app)


def test_cancel_life_plan_stop_and_revert():
    from disha.wellness.actions import apply_plan, cancel_plan
    for mode in ("stop", "revert"):
        repo, _ = _app_repo()
        res = {"title": "x", "changes": {"goal": {"name": "Accident", "target": 300000}, "monthly_cost": {"label": "Rehab", "amount": 2000}, "salary": 90000},
               "monthly_plan_proposal": {"month": "2026-12"}}
        base = (repo.get_form("u1"))["monthly_salary"]
        pid = repo.add_plan("u1", "life_plan", {}, res, "proposed")
        apply_plan(repo, pid)
        assert repo.list_goals("u1") and repo.get_adjustments("u1") and repo.get_form("u1")["monthly_salary"] == 90000
        out = cancel_plan(repo, pid, mode)
        assert not repo.list_goals("u1") and not repo.get_adjustments("u1")
        assert repo.get_plan(pid)["status"] == "cancelled"
        assert (repo.get_form("u1")["monthly_salary"] == base) == (mode == "revert")
        assert ("income" in out["undone"]) == (mode == "revert")


def test_dated_edit_schedules_applies_and_undoes():
    from datetime import date
    from disha.edits import add_edit, apply_due, cancel_edit
    repo, _ = _app_repo()
    form = repo.get_form("u1")
    form["emergency_fund"] = {"has_fund": True, "amount": 100000, "held_in": "savings"}
    repo.update_form_json("u1", form)
    e = add_edit(repo, "u1", "emergency_fund", None, {"amount": 150000}, "2026-12-01", today=date(2026, 11, 27))
    assert e["status"] == "scheduled" and repo.get_form("u1")["emergency_fund"]["amount"] == 100000
    apply_due(repo, "u1", date(2026, 12, 1))
    assert repo.get_form("u1")["emergency_fund"]["amount"] == 150000
    cancel_edit(repo, "u1", e["id"])
    assert repo.get_form("u1")["emergency_fund"]["amount"] == 100000


def test_loan_confirm_check_endpoint():
    _, c = _app_repo()
    r = c.post("/commitments/check", json={"kind": "loan", "principal": 500000, "interest_rate": 9, "tenure_months": 60, "started_on": "2024-03"})
    assert r.status_code == 200 and r.json()["instalments_total"] == 60 and r.json()["outstanding"] > 0


def test_emergency_cover_counts_bank_balance_and_monthly_saving():
    from datetime import date
    from disha.commitments import enrich
    f = enrich({"emergency_fund": {"has_fund": True, "amount": 0, "per_month": 20000, "started_on": "2026-01"}}, date(2026, 11, 27))
    assert f["emergency_fund"]["amount"] == 220000
