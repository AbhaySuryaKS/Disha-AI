import os
import sys
import uuid

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from disha.db import Repo
from tests.helpers import make_repo
from disha.graph import build_acquisition_graph
from disha.ingestion import file_sha256, parse_statement
from disha.synthetic import demo_form, make_statements
from disha.wellness import planners
from disha.wellness.actions import apply_plan, apply_review_option
from disha.wellness.context import compute_metrics, floor100, health_score, load_context
from disha.advisor import Advisor, _eval
from disha.wellness.graph import build_wellness_batch_graph

UID = "w1"
M = [(2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]


@pytest.fixture
def env(tmp_path):
    repo = make_repo()
    repo.record_consent(UID)
    files = make_statements(tmp_path / "base", M[:3])
    build_acquisition_graph(repo, delete_raw_files=False).invoke(
        {"user_id": UID, "form_data": demo_form(), "statement_paths": [str(p) for p in files.values()]},
        {"configurable": {"thread_id": "onb"}})
    return {"repo": repo, "tmp": tmp_path, "batch": build_wellness_batch_graph(repo), "adv": Advisor(repo)}


def add_month(env, month, overrides=None):
    """Generate one month's statement (same timeline as before) and ingest it."""
    d = env["tmp"] / uuid.uuid4().hex
    paths = make_statements(d, M, overrides=overrides)
    p = paths[month]
    env["repo"].add_statement(UID, p.name, file_sha256(p), parse_statement(p))


def run_batch(env, month=None):
    return env["batch"].invoke({"user_id": UID, **({"month": month} if month else {})})["result"]


def sep_plan(env):
    r = run_batch(env)
    assert r["run_month"] == "2026-09"
    return r["next_plan"]["plan"]


# ------------------------------------------------------------------------------------ metrics
def test_metrics_are_consistent(env):
    m = compute_metrics(load_context(env["repo"], UID))
    assert m["income"] == 60000 and m["has_data"] and len(m["months_used"]) == 3
    assert m["free_cash_flow"] == pytest.approx(m["income"] - m["fixed_total"] - m["emi_total"] - m["flexible_avg"] - m["invest_monthly"], abs=1)
    assert m["emi_total"] == 4500 and m["invest_monthly"] == 3000
    assert m["fixed_by_cat"]["rent"] == 15000 and m["fixed_by_cat"]["family_transfer"] == 5000     # undeclared family transfer is seen in statements
    assert m["safe_to_save"] % 100 == 0 and 0 < m["safe_to_save"] <= m["income"] - m["fixed_total"] - m["emi_total"] - m["invest_monthly"]
    b = m["budget"]
    assert b["invest_max"] == 15000 and b["ef_monthly_min"] == 6000 and b["flex_max"] == 9000 and b["needs_target"] == 21000 and b["needs_over"] > 0
    assert m["ef_months"] == pytest.approx(m["cover_months"], abs=0.01)
    h = health_score(m, None)
    assert 0 <= h["total"] <= 100 and set(h["parts"]) == {"savings_rate", "emergency_fund", "emi_load", "insurance", "budget_discipline"}


def test_batch_saves_next_month_plan_matching_safe_to_save(env):
    plan = sep_plan(env)
    m = compute_metrics(load_context(env["repo"], UID))
    assert plan["month"] == "2026-10" and set(plan["limits"]) == {"food_outside", "entertainment", "shopping"}
    assert plan["savings_target"] == m["safe_to_save"] and plan["recovery_target"] == 0
    assert env["repo"].get_active_monthly_plan(UID, "2026-10")["plan"]["savings_target"] == plan["savings_target"]


def test_batch_without_profile_or_data():
    repo = make_repo()
    assert build_wellness_batch_graph(repo).invoke({"user_id": "nobody"})["status"] == "no_profile"


# ------------------------------------------------------------------------- plan review (new feature)
def test_followed_plan_gets_a_compliment(env):
    plan = sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"ef_transfer": plan["savings_target"], "flex_scale": 0.5}})
    r = run_batch(env)
    rv = r["review"]
    assert rv["status"] == "followed" and rv["score"] >= 90 and rv["streak"] == 1
    assert rv["message"].startswith("Well done") and rv["options"] is None
    assert r["plan_month"] == "2026-11" and r["next_plan"]["source"] == "auto"


def test_streak_counts_consecutive_followed_months(env):
    plan = sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"ef_transfer": plan["savings_target"], "flex_scale": 0.5}})
    p2 = run_batch(env)["next_plan"]["plan"]
    add_month(env, (2026, 11), {(2026, 10): {"ef_transfer": plan["savings_target"], "flex_scale": 0.5}, (2026, 11): {"ef_transfer": p2["savings_target"], "flex_scale": 0.5}})
    rv = run_batch(env)["review"]
    assert rv["status"] == "followed" and rv["streak"] == 2 and "2 months in a row" in rv["message"]


def test_missed_plan_is_called_out_and_corrected(env):
    sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"food_scale": 1.8}})          # overspend food, no transfer
    r = run_batch(env)
    rv = r["review"]
    assert rv["status"] == "missed" and rv["score"] < 70
    assert "didn't follow" in rv["message"] and "food outside" in rv["message"]
    assert set(rv["options"]) == {"gentler", "stricter"}
    assert rv["options"]["gentler"]["months"] >= 3                        # catch-up is not crammed into one month
    assert rv["options"]["stricter"]["months"] < rv["options"]["gentler"]["months"]
    assert r["next_plan"]["source"] == "replan_default_gentler" and r["next_plan"]["plan"]["recovery_target"] > 0
    # the user picks the stricter plan -> new plan version for the month
    before = len(env["repo"].get_monthly_plans(UID, "2026-11"))
    out = apply_review_option(env["repo"], rv["id"], "stricter")
    assert out["accepted"] and len(env["repo"].get_monthly_plans(UID, "2026-11")) == before + 1
    assert env["repo"].get_review(UID, "2026-10")["accepted_option"] == "stricter"
    with pytest.raises(ValueError):
        apply_review_option(env["repo"], rv["id"], "nonsense")


def test_partly_followed(env):
    plan = sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"ef_transfer": 0.6 * plan["savings_target"], "food_scale": 1.1}})
    rv = run_batch(env)["review"]
    assert rv["status"] == "partial" and 70 <= rv["score"] < 90 and rv["options"] is None


def test_confirmed_emergency_is_excused(env):
    plan = sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"ef_transfer": plan["savings_target"], "extra": [(14, "APOLLO HOSPITAL BILL", 25000)]}})
    rv1 = run_batch(env)["review"]
    assert rv1["discipline"] == 0 and len(rv1["large_unplanned"]) == 1
    env["repo"].add_event(UID, "emergency", "2026-10-14", 25000, "medical", "hospital")
    rv2 = run_batch(env)["review"]
    assert rv2["discipline"] == 1 and rv2["large_unplanned"] == [] and len(rv2["large_excused"]) == 1
    assert rv2["score"] == pytest.approx(rv1["score"] + 10, abs=0.1)


def test_partial_month_gives_interim_check_only(env):
    sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"until_day": 15}})
    r = run_batch(env)
    assert r["review"]["status"] == "interim" and 0 < r["review"]["month_progress"] < 1
    assert r["next_plan"] is None and env["repo"].get_review(UID, "2026-10") is None
    assert "limit used" in r["review"]["message"]


def test_two_missed_months_trigger_realistic_mode(env):
    sep_plan(env)
    add_month(env, (2026, 10), {(2026, 10): {"food_scale": 1.8}})
    assert run_batch(env)["review"]["status"] == "missed"
    add_month(env, (2026, 11), {(2026, 10): {"food_scale": 1.8}, (2026, 11): {"food_scale": 1.8}})
    rv = run_batch(env)["review"]
    assert rv["status"] == "missed" and rv["consecutive_missed"] == 2
    assert list(rv["options"]) == ["realistic"] and "close to what you really spend" in rv["options"]["realistic"]["note"]


def test_no_plan_means_nothing_to_review(env):
    add_month(env, (2026, 10))
    ctx = load_context(env["repo"], UID)
    from disha.wellness.review import review_month
    assert review_month(ctx, "2026-10")["status"] == "no_plan"


# ------------------------------------------------------------------------------------- the five flows
def tool(env, name, uid=UID, **args):
    run = {"user_id": uid, "plan_id": None, "result": None, "used": []}
    out = getattr(env["adv"], "t_" + name)(uid, args, run)
    return {"result": out, "plan_id": run["plan_id"]}


def test_hike_flow(env):
    out = tool(env, "plan_salary_hike", new_monthly_salary=75000)
    r = out["result"]
    a = r["allocation"]
    assert r["decision"] == "plan" and r["delta"] == 15000
    assert sum(a.values()) == pytest.approx(15000, abs=1)
    assert a["lifestyle"] <= 0.30 * 15000 and a["emergency_fund_topup"] <= 0.30 * 15000
    assert env["repo"].get_form(UID)["monthly_salary"] == 75000                 # salary updated
    assert tool(env, "plan_salary_hike", new_monthly_salary=75000)["result"]["decision"] == "no_increase"
    assert apply_plan(env["repo"], out["plan_id"])["accepted"]
    assert env["repo"].get_active_monthly_plan(UID, r["monthly_plan_proposal"]["month"])["plan"]["sip_target"] == 3000 + a["sip_step_up"]


def test_hike_lifestyle_never_grows_faster_than_income():
    m = {"income": 40000, "flexible_avg": 8000, "flex_by_cat": {"food_outside": 8000}, "ef_gap": 100000, "ef_months": 2,
         "ef_target_months": 6, "insurance_gaps": [], "invest_monthly": 0, "fixed_total": 20000, "emi_total": 0,
         "free_cash_flow": 12000, "safe_to_save": 9600, "ef_held_in": "", "latest_balance": None, "committed": 20000,
         "fixed_by_cat": {"rent": 20000}}
    r = planners.salary_hike_plan(m, 50000, "2026-11")
    assert r["allocation"]["lifestyle"] == 2000 and r["why_lifestyle_is_capped"]       # 20 % flexible share of 50k = 10k, so +2k
    assert r["allocation"] == {"emergency_fund_topup": 3000, "insurance_budget": 0.0, "sip_step_up": 5000, "lifestyle": 2000}


def test_emergency_flow_and_recovery_plan_lifecycle(env):
    out = tool(env, "plan_emergency_expense", amount=45000, funded_from="emergency_fund")
    r = out["result"]
    assert r["decision"] == "plan" and r["uncovered"] == 45000
    gentle = r["options"]["gentle"]
    assert gentle["months"] * gentle["monthly_recovery"] >= 45000 and len(gentle["table"]) == gentle["months"]
    assert gentle["table"][-1]["ef_balance"] >= gentle["table"][0]["ef_balance"]
    assert env["repo"].get_events(UID)[0]["type"] == "emergency"
    res = apply_plan(env["repo"], out["plan_id"], "gentle")
    assert res["plan"]["recovery_target"] > 0
    active = env["repo"].get_latest_plan(UID, "recovery", "active")
    assert active["result"]["remaining"] == 45000
    nxt = run_batch(env)["next_plan"]                                           # the monthly run keeps honouring the recovery plan
    assert nxt["source"] == "recovery_active" and nxt["plan"]["recovery_target"] > 0
    # the invest advisor now says wait
    inv = tool(env, "investment_readiness", instrument="sip")["result"]
    assert inv["decision"] == "not_now" and "recent_large_expense" in inv["failed"] and inv["interim_amount"] == 0


def test_recovery_insured_and_infeasible_cases():
    m = {"free_cash_flow": -2000, "flexible_avg": 5000, "invest_monthly": 0, "emergency_fund": 10000, "flex_by_cat": {"food_outside": 5000}}
    assert planners.emergency_recovery_plan(m, 40000, "2026-11", insured_covered=40000)["decision"] == "no_plan_needed"
    r = planners.emergency_recovery_plan(m, 5_000_000, "2026-11")
    assert r["decision"] == "infeasible" and r["suggestions"]
    m2 = {"free_cash_flow": 10000, "flexible_avg": 10000, "invest_monthly": 3000, "emergency_fund": 10000, "flex_by_cat": {"food_outside": 10000}}
    plan = planners.emergency_recovery_plan(m2, 60000, "2026-11", funded_from="credit_card")
    assert plan["priority_note"] and "debt_left" in plan["options"]["gentle"]["table"][0]


def test_invest_go_and_stocks_trading_rules(env):
    ctx = load_context(env["repo"], UID)
    m = {**compute_metrics(ctx), "emergency_fund": 400000, "ef_months": 12.0, "has_health_cover": True, "emi_ratio": 0.1, "high_interest_debt": []}
    goals = [{"name": "laptop", "target_amount": 80000, "deadline": "2027-03-31"}]
    from datetime import date
    r = planners.invest_advisor(m, goals, "medium", "Balanced", [], "stocks", today=date(2026, 10, 30))
    assert r["decision"] == "go" and r["amount"] <= 0.7 * m["free_cash_flow"]
    assert sum(b["amount"] for b in r["split"]) <= r["amount"] and r["split"][0]["bucket"] == "fd_rd"      # 5-month goal -> deposits
    assert r["stocks_cap"]["max"] <= 0.10 * r["amount"] and all(b["platforms"] for b in r["split"])
    t = planners.invest_advisor(m, goals, "medium", "Balanced", [], "trading")
    assert "most individual traders lose money" in t["trading_warning"]
    beginner = planners.invest_advisor(m, [], "medium", "Newcomer", [], None)
    assert beginner["amount"] <= 0.20 * m["income"]


def test_invest_not_now_reports_eta(env):
    m = compute_metrics(load_context(env["repo"], UID))
    r = planners.invest_advisor({**m, "cover_months": 1.0}, [], "medium", None, [], instrument="sip")
    assert r["decision"] == "not_now" and "emergency_fund" in r["failed"] and r["eta_months_for_emergency_gate"] >= 1


def test_monthly_emi_formula_and_purchase_decisions():
    assert planners.monthly_emi(60000, 14, 12) == pytest.approx(5387.2, abs=0.5)
    assert planners.monthly_emi(60000, 0, 12) == 5000
    base = {"income": 60000, "emi_total": 4500, "free_cash_flow": 30000, "committed": 30000, "emergency_fund": 100000,
            "ef_held_in": "fd", "latest_balance": 200000, "safe_to_save": 15000}
    assert planners.emi_vs_full(base, 60000, 12, 14)["decision"] == "pay_full"                  # can pay, EMI costs extra
    assert planners.emi_vs_full(base, 60000, 12, 0)["decision"] == "emi"                        # no-cost EMI keeps cash free
    assert planners.emi_vs_full(base, 60000, 12, 0, discount_lost=3000)["decision"] == "pay_full"   # hidden cost
    tight = {**base, "free_cash_flow": 20000}                                                   # free EMI but 5,000 > 20% of free cash
    assert planners.emi_vs_full(tight, 60000, 12, 0)["decision"] == "pay_full"
    poor = {**base, "latest_balance": 40000}
    assert planners.emi_vs_full(poor, 60000, 12, 14)["decision"] == "emi"                       # cannot pay, EMI fits
    broke = {**poor, "free_cash_flow": 2000, "safe_to_save": 1500}
    r = planners.emi_vs_full(broke, 60000, 12, 14)
    assert r["decision"] == "wait_or_cheaper" and r["wait_months"] == 40 and "free cash flow" in r["why"]
    dip = {**base, "ef_held_in": "savings", "latest_balance": 150000, "emergency_fund": 100000}
    r = planners.emi_vs_full(dip, 60000, 12, 14)
    assert r["decision"] == "pay_full_from_fund" and "emergency fund" in r["why"] and "your call" in r["why"]
    thin = {**dip, "emergency_fund": 40000, "latest_balance": 90000}
    assert planners.emi_vs_full(thin, 60000, 12, 14)["decision"] != "pay_full_from_fund"
    unknown = {**base, "latest_balance": None}
    assert planners.emi_vs_full(unknown, 60000, 12, 14)["decision"] == "need_balance"


def test_purchase_flow_through_the_chat(env):
    out = tool(env, "evaluate_purchase", item="laptop", price=60000, tenure_months=12, annual_rate=14)
    assert out["result"]["item"] == "laptop" and out["plan_id"]
    assert out["result"]["emi"]["monthly"] == pytest.approx(5387.2, abs=0.5)
    long = tool(env, "evaluate_purchase", item="laptop", price=60000, tenure_months=36, annual_rate=14)["result"]
    assert long["emi"]["tenure_months"] == 36 and long["emi"]["monthly"] < 2100
    table = tool(env, "emi_calculator", principal=60000, annual_rate=14)["result"]["options"]
    assert [r["tenure_months"] for r in table] == [6, 12, 18, 24, 36, 48, 60]


def test_new_earner_blueprint_without_statements():
    repo = make_repo()
    repo.record_consent("riya")
    form = {"name": "Riya", "city": "Pune", "monthly_salary": 30000, "earning_start_date": "2026-08-01",
            "expenses": [{"label": "rent", "amount_monthly": 9000}, {"label": "outside food", "amount_monthly": 2500}]}
    build_acquisition_graph(repo).invoke({"user_id": "riya", "form_data": form, "statement_paths": []}, {"configurable": {"thread_id": "r"}})
    r = Advisor(repo).t_starter_plan("riya", {}, {"user_id": "riya", "plan_id": None, "result": None})
    assert r["type"] == "blueprint" and r["surplus"] == 18500
    ef = r["emergency_fund"]
    assert ef["target_3_months"] == 3 * 9000 and ef["monthly_contribution"] == floor100(0.6 * 18500)
    assert ef["months_to_3"] == -(-27000 // 11100) and r["protection"]                     # no health cover listed -> flagged
    assert sum(r["spend_split"][k] for k in ("fixed", "flexible", "saving")) == pytest.approx(1.0, abs=0.01)


# ------------------------------------------------------------------------------ router, writer, misc
def test_calculator_is_safe_and_exact():
    import ast
    assert _eval(ast.parse("45000*12/0.35", mode="eval")) == pytest.approx(1542857.14, abs=0.01)
    for bad in ("__import__('os').system('x')", "open('f')", "9**9**9"):
        with pytest.raises(Exception):
            _eval(ast.parse(bad, mode="eval"))


def test_growth_projection_matches_formula(env):
    r = tool(env, "growth_projection", monthly_amount=5000, annual_return_pct=12, years=10)["result"]
    assert r["invested"] == 600000 and r["future_value"] == pytest.approx(1150193, rel=0.001)


def test_delete_my_data_removes_wellness_tables(env):
    tool(env, "plan_salary_hike", new_monthly_salary=75000)
    sep_plan(env)
    env["repo"].delete_user(UID)
    for t in ("monthly_plans", "plans", "plan_reviews", "events", "salary_history"):
        assert env["repo"].count(t, UID) == 0


def test_advisor_refuses_emi_the_user_cannot_carry(env):
    r = tool(env, "evaluate_purchase", item="car", price=1500000, tenure_months=36, annual_rate=10)["result"]
    assert r["decision"] != "emi" and r["hard_stops"]
    ok = tool(env, "evaluate_purchase", item="phone", price=6000, tenure_months=6, annual_rate=0)["result"]
    assert "hard_stops" in ok


def test_salary_rules_cap_personal_spend_and_protect_the_ef_contribution(env):
    plan = sep_plan(env)
    assert plan["flex_total"] <= 9000 and plan["flex_cap"] == 9000
    assert plan["savings_target"] >= 6000 and plan["ef_monthly_min"] == 6000
    assert plan["needs_glide"]["over"] > 0 and plan["needs_glide"]["step"] > 0
    m = compute_metrics(load_context(env["repo"], UID))
    inv = planners.invest_advisor({**m, "ef_months": 4, "high_interest_debt": False, "has_health_cover": True, "free_cash_flow": 100000},
                                  [], "medium", None, [])
    assert inv["decision"] == "go" and inv["amount"] <= m["budget"]["invest_room"] <= 15000 - 3000 + 1
