"""Tests for Agent 3 (Fraud & Trust), Agent 4 (Life Event), Agent 5 (Engagement), the pipeline and the daily job."""
import os
import sys
import uuid
from datetime import date

import pandas as pd
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from disha import pipeline as pipeline_mod
from disha.db import Repo
from disha.engage.graph import build_engagement_graph
from disha.graph import build_acquisition_graph
from disha.ingestion import file_sha256, parse_statement
from disha.jobs import run_daily
from disha.life.detect import detect_events
from disha.life.graph import build_life_detect_graph, build_life_respond_graph
from disha.pipeline import build_pipeline_graph
from disha.synthetic import demo_form, make_statements
from disha.trust import rules
from disha.trust.graph import build_fraud_scan_graph, build_trust_graph, extract_query, resolve_alert
from disha.trust.scan import scan_transactions
from disha.wellness.actions import apply_plan
from disha.advisor import Advisor
from disha.wellness.graph import build_wellness_batch_graph
from tests.helpers import make_repo

UID = "a345"
M = [(2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]
OFFICIAL = {"sebi.gov.in": "SEBI", "rbi.org.in": "RBI"}


@pytest.fixture
def env(tmp_path):
    repo = make_repo()
    repo.record_consent(UID)
    files = make_statements(tmp_path / "base", M[:3])
    build_acquisition_graph(repo, delete_raw_files=False).invoke(
        {"user_id": UID, "form_data": demo_form(), "statement_paths": [str(p) for p in files.values()]},
        {"configurable": {"thread_id": "o-" + uuid.uuid4().hex[:6]}})
    return {"repo": repo, "tmp": tmp_path}


def add_month(env, month, overrides=None):
    paths = make_statements(env["tmp"] / uuid.uuid4().hex, M, overrides=overrides)
    p = paths[month]
    env["repo"].add_statement(UID, p.name, file_sha256(p), parse_statement(p))


def df(rows):
    """rows: (date, narration, debit, credit, category)"""
    d = pd.DataFrame(rows, columns=["txn_date", "narration", "debit", "credit", "category"])
    d["txn_date"] = pd.to_datetime(d["txn_date"])
    d["id"], d["balance"] = range(len(d)), 1000.0
    d["txn_hash"] = [f"h{i}" for i in range(len(d))]
    return d


# ======================================================================== Agent 3: trust rules
def test_scam_offer_is_flagged_and_never_called_safe():
    r = rules.assess("Join our crypto presale! Guaranteed 5% per week, refer friends for commission. Contact on telegram group. Limited slots",
                     "http://sebi-invest.xyz", None, OFFICIAL)
    ids = {f["id"] for f in r["flags"]}
    assert r["verdict"] == "likely_scam" and {"guaranteed", "referral_chain", "unrealistic_return", "domain", "unknown_crypto_launch"} <= ids
    assert r["returns"][0]["annual_pct"] == 260.0


def test_plain_fixed_deposit_has_no_red_flags_but_is_not_called_safe():
    r = rules.assess("Open a 5 year fixed deposit with a scheduled bank at 7% per annum")
    assert r["verdict"] == "no_red_flags_found" and r["flags"] == []


def test_critical_rules_force_likely_scam():
    assert rules.assess("Share the OTP and install anydesk so we can activate your investment")["verdict"] == "likely_scam"
    assert rules.assess("Pay a 10% tax first, then you can withdraw your profit")["verdict"] == "likely_scam"


def test_lookalike_and_official_domains():
    assert rules.domain_check("https://www.sebi.gov.in/investors", OFFICIAL)["matches_official"] == "SEBI"
    bad = rules.domain_check("https://sebi-india-invest.com", OFFICIAL)
    assert bad["matches_official"] is None and any("looks like SEBI" in f for f in bad["flags"])
    assert rules.registrable_domain("https://login.example.co.in/x") == "example.co.in"


def test_registration_format_is_checked_but_not_treated_as_proof():
    ok = rules.check_registration("inz000012345")
    assert ok["format_ok"] and ok["type"] == "SEBI stock broker" and "not proof" in ok["message"]
    assert not rules.check_registration("SEBI-12345")["format_ok"]
    r = rules.assess("SEBI registered advisor", None, "SEBI-12345", OFFICIAL)
    assert "bad_registration" in {f["id"] for f in r["flags"]}


def test_claiming_registration_without_a_number_is_flagged():
    r = rules.assess("We are SEBI registered and offer stock tips")
    assert {"claims_regulator", "claim_without_number"} <= {f["id"] for f in r["flags"]}


def test_extract_query():
    q = extract_query('Is "QuickProfit Capital" at www.quickprofit.xyz with INZ000012345 legit?')
    assert q["url"] == "www.quickprofit.xyz" and q["reg_no"] == "INZ000012345" and q["name"] == "QuickProfit Capital"


def test_trust_graph_end_to_end(env):
    repo = env["repo"]
    seen = []

    def lookup(name, domain):
        seen.append((name, domain))
        return [{"title": "Investor alert", "snippet": "Listed in a regulator warning", "url": "https://example.org/a"}]

    g = build_trust_graph(repo, lookup=lookup)
    out = g.invoke({"user_id": UID, "query": {"description": 'New coin "MoonX" at moonx.xyz doubles your money in 30 days, refer friends'}})
    r = out["result"]
    assert r["verdict"] == "likely_scam" and r["evidence"] and seen == [("MoonX", "moonx.xyz")]
    assert r["crypto_note"] and "predict" in r["crypto_note"]
    assert (r["speculative_cap"] == 0.0) == ("Not now" in r["speculative_cap_reason"])
    assert r["alternatives"] and all(a["regulator"] for a in r["alternatives"])
    assert r["report_channels"] and any("1930" in c["do"] for c in r["report_channels"])
    saved = repo.list_trust_checks(UID)
    assert len(saved) == 1 and saved[0]["verdict"] == "likely_scam"


def test_lookup_cannot_change_the_score(env):
    q = {"description": "Open a fixed deposit with a bank"}
    plain = build_trust_graph(env["repo"]).invoke({"user_id": UID, "query": q})["result"]
    fancy = build_trust_graph(env["repo"], lookup=lambda n, d: [{"title": "x"}]).invoke({"user_id": UID, "query": {**q, "name": "Bank"}})["result"]
    assert plain["risk_score"] == fancy["risk_score"]


def test_registry_is_read_from_the_database(env):
    repo = env["repo"]
    build_trust_graph(repo)
    assert {e["kind"] for e in repo.registry()} >= {"official_site", "alt_fd_rd", "alt_index_sip"}
    repo.upsert_registry([{"name": "My Test Bank FD", "kind": "alt_fd_rd", "regulator": "RBI", "source_url": "https://x", "verified_on": "2026-10-01"}])
    out = build_trust_graph(repo).invoke({"user_id": UID, "query": {"description": "guaranteed 30% monthly scheme"}})["result"]
    assert any(a["name"] == "My Test Bank FD" and a["verified_on"] == "2026-10-01" for a in out["alternatives"])


# ======================================================================== Agent 3: transaction scan
def test_scan_patterns():
    rows = []
    for d in range(1, 8):                                                       # normal history: groceries ~1500
        rows.append((f"2026-09-0{d}", f"BIGBASKET GROCERY {d}", 1500, 0, "groceries"))
    rows += [("2026-09-10", "UPI-RAHUL TRADERS", 4999, 0, "shopping"), ("2026-09-11", "UPI-RAHUL TRADERS", 4999, 0, "shopping"),
             ("2026-09-12", "UPI-QUICKPAY", 2, 0, "other"), ("2026-09-13", "UPI-QUICKPAY", 9000, 0, "other"),
             ("2026-09-14", "UPI-UNKNOWN MERCHANT", 55000, 0, "shopping"),
             ("2026-09-15", "NEFT-STRANGER", 0, 40000, "other_income"), ("2026-09-15", "UPI-ACCT 99", 39000, 0, "other"),
             ("2026-09-16", "BETWAY CASINO", 800, 0, "other"),
             ("2026-09-01", "NEFT-ACME-SALARY", 0, 60000, "salary"), ("2026-09-05", "UPI-LANDLORD RENT", 15000, 0, "rent")]
    kinds = {(a["kind"]) for a in scan_transactions(df(rows), income=60000)}
    assert {"duplicate_charge", "test_then_large", "unusual_amount", "pass_through", "risky_merchant"} <= kinds


def test_scan_ignores_rent_salary_and_normal_spend():
    rows = [("2026-09-01", "NEFT-ACME-SALARY", 0, 60000, "salary"), ("2026-09-05", "UPI-LANDLORD RENT", 15000, 0, "rent"),
            ("2026-10-01", "NEFT-ACME-SALARY", 0, 60000, "salary"), ("2026-10-05", "UPI-LANDLORD RENT", 15000, 0, "rent"),
            ("2026-10-06", "SWIGGY ORDER", 700, 0, "food_outside")]
    assert scan_transactions(df(rows), income=60000) == []


def test_scan_graph_is_idempotent_and_notifies_on_high(env):
    repo = env["repo"]
    add_month(env, (2026, 10), {(2026, 10): {"extra": [(20, "UPI-QUICKPAY", 2), (21, "UPI-QUICKPAY", 9000)]}})
    scan = build_fraud_scan_graph(repo)
    r1 = scan.invoke({"user_id": UID})["result"]
    assert r1["new"] >= 1 and r1["by_severity"]["high"] >= 1
    r2 = scan.invoke({"user_id": UID})["result"]
    assert r2["new"] == 0 and r2["open"] == r1["open"]
    notes = repo.list_notifications(UID)
    assert any(n["kind"] == "fraud_alert" for n in notes)
    assert len([n for n in notes if n["kind"] == "fraud_alert"]) == r1["by_severity"]["high"]


def test_resolve_alert(env):
    repo = env["repo"]
    aid = repo.add_fraud_alert(UID, "hh", "unusual_amount", "high", {"date": "2026-09-01", "narration": "X", "debit": 1.0, "credit": 0, "why": "w"})
    assert repo.add_fraud_alert(UID, "hh", "unusual_amount", "high", {}) is None             # no duplicates
    mine = resolve_alert(repo, aid, True)
    assert mine["status"] == "dismissed_mine" and mine["next_steps"] == []
    aid2 = repo.add_fraud_alert(UID, "h2", "burst", "medium", {"date": "d", "narration": "n", "debit": 1.0, "credit": 0, "why": "w"})
    not_me = resolve_alert(repo, aid2, False)
    assert not_me["status"] == "reported_not_me" and any("1930" in s for s in not_me["next_steps"])
    assert repo.list_fraud_alerts(UID, "open") == []


# ======================================================================== Agent 4: detection
def months_df(sal_by_month, extra=()):
    rows = []
    for mth, sal in sal_by_month.items():
        if sal:
            rows.append((f"{mth}-01", "NEFT-ACME-SALARY", 0, sal, "salary"))
        rows.append((f"{mth}-05", "UPI-LANDLORD RENT", 15000, 0, "rent"))
        rows.append((f"{mth}-20", "SWIGGY", 500, 0, "food_outside"))
    return df(rows + list(extra))


def types(evs):
    return sorted(e["type"] for e in evs)


def test_detect_salary_up_and_known_salary():
    t = months_df({"2026-07": 60000, "2026-08": 60000, "2026-09": 70000})
    assert types(detect_events(t, 60000)) == ["salary_up"]
    assert detect_events(t, 70000) == []                                        # we already know the new salary
    cut = detect_events(months_df({"2026-07": 60000, "2026-08": 60000, "2026-09": 45000}), 60000)
    assert types(cut) == ["salary_down"] and cut[0]["detail"] == {"old": 60000.0, "new": 45000.0}


def test_detect_income_gap_and_emergency_and_new_loan():
    gap = months_df({"2026-07": 60000, "2026-08": 60000, "2026-09": 0})
    assert "income_gap" in types(detect_events(gap, 60000))
    t = months_df({"2026-07": 60000, "2026-08": 60000, "2026-09": 60000},
                  [("2026-09-10", "APOLLO HOSPITAL", 45000, 0, "medical"),
                   ("2026-08-12", "BAJAJ FINSERV EMI LOAN", 4000, 0, "loan_emi"),
                   ("2026-09-12", "BAJAJ FINSERV EMI LOAN", 4000, 0, "loan_emi"),
                   ("2026-09-14", "HDFC CAR LOAN EMI", 9000, 0, "loan_emi")])
    evs = detect_events(t, 60000)
    em = [e for e in evs if e["type"] == "emergency"]
    assert len(em) == 1 and em[0]["amount"] == 45000 and em[0]["category"] == "medical"
    assert [e for e in evs if e["type"] == "new_loan"] and any("emi" in e["dedupe_key"] for e in evs)


def test_detect_keyword_events_and_skips_rent():
    t = months_df({"2026-07": 60000, "2026-08": 60000},
                  [("2026-08-15", "SRI KALYANA MANDAPA WEDDING", 80000, 0, "other"), ("2026-08-16", "UPI-LANDLORD RENT", 60000, 0, "rent")])
    evs = detect_events(t, 60000)
    assert "wedding_spend" in types(evs) and not any(e["category"] == "rent" for e in evs)
    assert sum(1 for e in evs if "80000" in str(e["amount"]) or e["amount"] == 80000) == 1    # one debit -> one event


def test_detect_graph_proposes_notifies_and_never_repeats(env):
    repo = env["repo"]
    add_month(env, (2026, 10), {(2026, 10): {"extra": [(9, "APOLLO HOSPITAL", 45000)]}})
    g = build_life_detect_graph(repo)
    r = g.invoke({"user_id": UID})["result"]
    assert r["new"] == 1 and r["pending"][0]["type"] == "emergency" and r["pending"][0]["status"] == "proposed"
    assert any(n["kind"] == "life_event" for n in repo.list_notifications(UID))
    assert g.invoke({"user_id": UID})["result"]["new"] == 0
    life = build_life_respond_graph(repo)
    life.invoke({"user_id": UID, "mode": "dismiss", "event_id": r["pending"][0]["id"]})
    assert g.invoke({"user_id": UID})["result"]["new"] == 0 and repo.get_events(UID, status="proposed") == []   # dismissed stays dismissed


# ======================================================================== Agent 4: responding
def test_confirm_detected_emergency_builds_recovery_plan(env):
    repo = env["repo"]
    add_month(env, (2026, 10), {(2026, 10): {"extra": [(9, "APOLLO HOSPITAL", 45000)]}})
    ev = build_life_detect_graph(repo).invoke({"user_id": UID})["result"]["pending"][0]
    life = build_life_respond_graph(repo)
    out = life.invoke({"user_id": UID, "mode": "confirm", "event_id": ev["id"], "answers": {"funded_from": "emergency_fund"}})
    assert out["plan_id"] and out["result"]["plan"]["decision"] in ("plan", "infeasible")
    assert "months" in out["answer"].lower() and "45,000" in out["answer"]
    assert repo.get_event(ev["id"])["status"] == "confirmed"
    assert apply_plan(repo, out["plan_id"], "gentle")["type"] == "recovery"
    with pytest.raises(ValueError):                                              # unknown event id
        life.invoke({"user_id": UID, "mode": "dismiss", "event_id": 999999})


def test_events_belong_to_their_user(env):
    repo = env["repo"]
    eid = repo.add_event("someone-else", "emergency", "2026-10-01", 1000.0, status="proposed")
    with pytest.raises(ValueError):
        build_life_respond_graph(repo).invoke({"user_id": UID, "mode": "confirm", "event_id": eid})
    with pytest.raises(ValueError):
        build_life_respond_graph(repo).invoke({"user_id": UID, "mode": "dismiss", "event_id": eid})


def test_job_loss_declared_gives_runway_and_lean_plan(env):
    repo = env["repo"]
    out = build_life_respond_graph(repo).invoke({"user_id": UID, "mode": "declare", "message": "I lost my job today"})
    r = out["result"]
    assert r["kind"] == "job_loss" and r["numbers"]["runway_months"] is not None and r["status"] in ("urgent", "tight", "healthy")
    assert r["monthly_plan_proposal"]["sip_target"] == 0.0 and r["monthly_plan_proposal"]["savings_target"] == 0.0
    assert "lean budget" in out["answer"] and "Pause your SIP" in out["answer"]
    assert apply_plan(repo, out["plan_id"])["type"] == "job_loss"
    month = r["monthly_plan_proposal"]["month"]
    assert repo.get_active_monthly_plan(UID, month)["plan"]["sip_target"] == 0.0


def test_goal_event_asks_then_plans(env):
    repo = env["repo"]
    life = build_life_respond_graph(repo)
    a = life.invoke({"user_id": UID, "mode": "declare", "message": "I am getting married next year", "today": "2026-10-30"})
    assert a["result"]["needs"]["field"] == "goal" and "cost" in a["answer"]
    b = life.invoke({"user_id": UID, "mode": "declare", "message": "about 3 lakh", "today": "2026-10-30"})
    r = b["result"]
    assert r["kind"] == "goal" and r["numbers"]["target"] == 300000 and r["numbers"]["months"] == 12       # 'next year' from the first message
    assert r["numbers"]["monthly_needed"] == 25000 and r["numbers"]["feasible"] is False
    assert "not doable" in b["answer"] and r["numbers"]["affordable_target"] < 300000
    pid = b["plan_id"]
    assert apply_plan(repo, pid)["type"] == "goal_event" and repo.list_goals(UID)[0]["name"] == "marriage"


def test_goal_with_everything_in_one_message(env):
    out = build_life_respond_graph(env["repo"]).invoke(
        {"user_id": UID, "mode": "declare", "message": "I want to buy a house, down payment 5 lakh by December 2027", "today": "2026-10-30"})
    n = out["result"]["numbers"]
    assert n["months"] == 14 and n["target"] == 500000 and n["max_new_emi"] >= 0 and "40%" in out["answer"]


def test_salary_cut_and_relocation_flow(env):
    repo = env["repo"]
    life = build_life_respond_graph(repo)
    asked = life.invoke({"user_id": UID, "mode": "declare", "message": "I took a pay cut"})
    assert asked["result"]["needs"]["field"] == "new_salary"
    done = life.invoke({"user_id": UID, "mode": "declare", "message": "it is now 40000"})
    n = done["result"]["numbers"]
    assert n["new_income"] == 40000 and n["drop"] == 20000 and repo.get_form(UID)["monthly_salary"] == 40000
    assert n["new_safe_to_save"] <= n["old_safe_to_save"]
    q = life.invoke({"user_id": UID, "mode": "declare", "message": "I'm moving to Mumbai"})
    assert q["result"]["needs"]["field"] == "new_rent"
    r = life.invoke({"user_id": UID, "mode": "declare", "message": "rent will be 25000"})["result"]
    assert r["kind"] == "relocation" and r["numbers"]["rent_change"] == 10000


def test_income_gap_needs_an_answer_then_branches(env):
    repo = env["repo"]
    eid = repo.add_event(UID, "income_gap", "2026-10-20", 0.0, "salary", "No salary", status="proposed", source="detected")
    life = build_life_respond_graph(repo)
    ask = life.invoke({"user_id": UID, "mode": "confirm", "event_id": eid})
    assert ask["result"]["needs"]["options"] == ["job_loss", "delayed", "other"]
    assert repo.get_event(eid)["status"] == "proposed"
    life.invoke({"user_id": UID, "mode": "confirm", "event_id": eid, "answers": {"option": "delayed"}})
    assert repo.get_event(eid)["status"] == "dismissed"


def test_life_events_through_the_advisor_tools(env):
    adv = Advisor(env["repo"])
    run = {"user_id": UID, "plan_id": None, "result": None}
    a = adv.t_plan_life_event(UID, {"description": "I'm getting married in 6 months"}, run)
    assert a["needs"] and not run["plan_id"]
    b = adv.t_plan_life_event(UID, {"description": "it should cost around 2 lakh"}, run)
    assert b["numbers"]["months"] == 6 and run["plan_id"]
    t = adv.t_check_scheme(UID, {"description": "is this crypto coin legit? guaranteed 3% per day"}, run)
    assert t["verdict"] in ("likely_scam", "high_risk")


# ======================================================================== Agent 5: engagement
def seed_reviews(env):
    """September plan exists; October arrives; review is saved."""
    batch = build_wellness_batch_graph(env["repo"])
    batch.invoke({"user_id": UID})                                              # reviews Aug->Sep, saves the October plan
    return batch


def test_engagement_statement_due_and_dedupe(env):
    repo = env["repo"]
    eng = build_engagement_graph(repo)
    eng.invoke({"user_id": UID, "today": "2026-10-05"})                          # September is uploaded: nothing is due
    assert not any(n["kind"] == "statement_due" for n in repo.list_notifications(UID))
    r2 = eng.invoke({"user_id": UID, "today": "2026-11-05"})["result"]           # October is missing: due
    due = [n for n in repo.list_notifications(UID) if n["kind"] == "statement_due"]
    assert len(due) == 1 and "2026-10" in due[0]["title"] and r2["unread"] >= 1
    assert eng.invoke({"user_id": UID, "today": "2026-11-05"})["result"]["created"] == 0   # same day again: nothing new


def test_engagement_pace_warning_mid_month(env):
    repo = env["repo"]
    seed_reviews(env)
    add_month(env, (2026, 10), {(2026, 10): {"food_scale": 1.9, "until_day": 16}})
    build_engagement_graph(repo).invoke({"user_id": UID, "today": "2026-10-17"})
    pace = [n for n in repo.list_notifications(UID) if n["kind"] == "pace_warning"]
    assert pace and all("limit" in n["body"] for n in pace)
    assert any("food outside" in n["body"] for n in pace)


def test_engagement_review_result_digest_and_streak(env):
    repo = env["repo"]
    batch = seed_reviews(env)
    add_month(env, (2026, 10), {(2026, 10): {"food_scale": 1.9}})
    assert batch.invoke({"user_id": UID})["result"]["review"]["status"] == "missed"
    eng = build_engagement_graph(repo)
    eng.invoke({"user_id": UID, "today": "2026-11-03"})
    notes = repo.list_notifications(UID)
    rr = next(n for n in notes if n["kind"] == "review_result")
    assert rr["payload"]["status"] == "missed" and rr["payload"]["priority"] == 1 and "choose how" in rr["body"].lower()
    dg = next(n for n in notes if n["kind"] == "digest")
    assert "2026-10" in dg["title"] and "Health score" in dg["body"]
    # a streak of three followed months earns a badge
    repo.save_review(UID, "2026-11", 1, 95.0, "followed", {}, "Great month", None, streak=3)
    with repo.tx() as t:
        t.run("UPDATE notifications SET created_at=?", ("2026-11-03T00:00:00+00:00",))
    eng.invoke({"user_id": UID, "today": "2026-12-03"})
    assert any(n["kind"] == "streak" and n["payload"]["streak"] == 3 for n in repo.list_notifications(UID))


def test_engagement_caps_and_opt_out(env):
    repo = env["repo"]
    seed_reviews(env)
    add_month(env, (2026, 10), {(2026, 10): {"food_scale": 1.9, "until_day": 16, "extra": [(10, "UPI-RANDOM", 4999), (11, "UPI-RANDOM", 4999)]}})
    repo.set_settings(UID, {"max_per_week": 1})
    build_engagement_graph(repo).invoke({"user_id": UID, "today": "2026-10-17"})
    normal = [n for n in repo.list_notifications(UID) if n["payload"].get("priority", 2) > 1]
    assert len(normal) <= 1
    repo.set_settings(UID, {"nudges": False})
    before = len(repo.list_notifications(UID))
    build_engagement_graph(repo).invoke({"user_id": UID, "today": "2026-12-20"})
    new = repo.list_notifications(UID)[: len(repo.list_notifications(UID)) - before]
    assert all(n["payload"].get("priority") == 1 for n in new)
    assert repo.get_settings(UID)["nudges"] is False
    assert repo.set_settings(UID, {"max_per_week": 99, "bogus": 1})["max_per_week"] == 14      # clamped, unknown keys ignored


def test_engagement_emergency_fund_milestone(env):
    repo = env["repo"]
    form = repo.get_form(UID)
    form["emergency_fund"] = {"has_fund": True, "amount": 60000, "held_in": "savings"}               # about a third of the target
    repo.update_form_json(UID, form)
    build_engagement_graph(repo).invoke({"user_id": UID, "today": "2026-10-05"})
    ef = [n for n in repo.list_notifications(UID) if n["kind"] == "ef_milestone"]
    assert len(ef) == 1 and 25 <= ef[0]["payload"]["pct"] < 50 and "25%" in ef[0]["title"]
    form["emergency_fund"]["amount"] = 900000
    repo.update_form_json(UID, form)
    build_engagement_graph(repo).invoke({"user_id": UID, "today": "2026-10-06"})
    assert any("complete" in n["title"].lower() and n["kind"] == "ef_milestone" for n in repo.list_notifications(UID))


# ======================================================================== pipeline and daily job
def test_pipeline_runs_every_step(env):
    repo = env["repo"]
    add_month(env, (2026, 10), {(2026, 10): {"extra": [(9, "APOLLO HOSPITAL", 45000)]}})
    res = build_pipeline_graph(repo).invoke({"user_id": UID, "today": "2026-11-05"})["result"]
    assert res["errors"] == {}
    s = res["steps"]
    assert set(s) == {"fraud_scan", "life_detect", "wellness_monthly", "engagement"}
    assert s["life_detect"]["new"] >= 1 and s["wellness_monthly"]["plan_month"] == "2026-11" and s["engagement"]["created"] >= 1


def test_pipeline_isolates_failures(env, monkeypatch):
    class Boom:
        def invoke(self, _):
            raise RuntimeError("scanner exploded")
    monkeypatch.setattr(pipeline_mod, "build_fraud_scan_graph", lambda repo: Boom())
    res = build_pipeline_graph(env["repo"]).invoke({"user_id": UID})["result"]
    assert "fraud_scan" in res["errors"] and "scanner exploded" in res["errors"]["fraud_scan"]
    assert res["steps"]["wellness_monthly"]["plan_month"]                       # the rest still ran


def test_daily_job_runs_all_users_and_survives_reruns(env):
    repo = env["repo"]
    repo.record_consent("bob")
    build_acquisition_graph(repo).invoke({"user_id": "bob", "form_data": {"name": "B", "city": "X", "monthly_salary": 30000, "earning_start_date": "2026-08-01",
                                                                         "expenses": [{"label": "rent", "amount_monthly": 9000}]}, "statement_paths": []},
                                         {"configurable": {"thread_id": "bob"}})
    out = run_daily(repo, date(2026, 11, 5))
    assert out["users"] == 2 and out["errors"] == {}
    n1 = len(repo.list_notifications(UID))
    run_daily(repo, date(2026, 11, 5))
    assert len(repo.list_notifications(UID)) == n1                              # idempotent


def test_advisory_lock_blocks_a_second_instance(env):
    repo = env["repo"]
    with repo.advisory_lock("disha_daily_job") as first:
        assert first is True
        if repo.pg:                                                              # PostgreSQL only: a second app instance
            other = Repo(repo.dsn, pool_size=2)
            assert run_daily(other) == {"skipped": "another instance is already running the daily job"}
            other.close()
    with repo.advisory_lock("disha_daily_job") as again:
        assert again is True                                                     # released afterwards


def test_delete_my_data_covers_the_new_tables(env):
    repo = env["repo"]
    repo.add_fraud_alert(UID, "x", "burst", "low", {})
    repo.add_notification(UID, "digest", "t", "b", {}, "k")
    repo.add_goal(UID, "g", 1.0, None)
    repo.add_trust_check(UID, {}, "caution", 20, {})
    repo.set_settings(UID, {"max_per_week": 2})
    repo.delete_user(UID)
    for t in ("fraud_alerts", "notifications", "goals", "trust_checks", "user_settings", "events", "plans", "transactions", "profiles"):
        assert repo.count(t, UID) == 0, t
