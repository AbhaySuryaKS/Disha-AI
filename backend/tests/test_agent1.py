import copy
import os
import sys

import pytest
from langgraph.types import Command

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from disha.db import Repo
from tests.helpers import make_repo
from disha.graph import build_acquisition_graph
from disha.ingestion import find_gaps, mask_numbers, parse_statement
from disha.synthetic import demo_form, make_statements
from disha.tools import classify_expense_label, label_category

MONTHS = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]
UID = "u1"


def cfg(name="t"):
    return {"configurable": {"thread_id": name}}


@pytest.fixture
def repo():
    return make_repo()


def run(repo, form, paths, consent=True, thread="t", **kw):
    g = build_acquisition_graph(repo, delete_raw_files=False, **kw)
    if consent:
        repo.record_consent(UID)
    return g, g.invoke({"user_id": UID, "form_data": form, "statement_paths": [str(p) for p in paths]}, cfg(thread))


def test_blocked_without_consent(repo, tmp_path):
    _, out = run(repo, demo_form(), [], consent=False)
    assert out["status"] == "blocked"
    assert repo.get_profile(UID) is None                       # nothing saved


def test_invalid_form_reports_errors_and_saves_nothing(repo):
    bad = demo_form()
    bad["monthly_salary"] = -5
    _, out = run(repo, bad, [])
    assert out["status"] == "invalid"
    assert any("monthly_salary" in e for e in out["errors"])
    assert repo.get_profile(UID) is None


def test_invests_true_without_investments_is_rejected(repo):
    bad = demo_form()
    bad["investments"] = []
    _, out = run(repo, bad, [])
    assert out["status"] == "invalid" and any("investments" in e for e in out["errors"])


def test_happy_path_complete_statements(repo, tmp_path):
    files = make_statements(tmp_path, MONTHS)
    _, out = run(repo, demo_form(), files.values())
    assert "__interrupt__" not in out
    assert out["status"] == "ready"
    assert out["gaps"]["missing_months"] == [] and out["gaps"]["balance_breaks"] == []
    assert out["result"]["statement_preview"]["transactions"] == 92
    flagged = {c["category"] for c in out["result"]["declared_vs_actual"] if c["flagged"]}
    assert "food_outside" in flagged                           # declared 3,000 vs actual ~7,300
    assert repo.get_profile(UID)["persona"] == out["persona"]["name"]


def test_missing_month_pauses_then_resumes_with_upload(repo, tmp_path):
    files = make_statements(tmp_path, MONTHS, skip=[(2026, 9)])
    g, out = run(repo, demo_form(), files.values(), thread="gap")
    assert "__interrupt__" in out
    assert out["__interrupt__"][0].value["missing_months"] == ["2026-09"]
    sept = make_statements(tmp_path, MONTHS)[(2026, 9)]
    out = g.invoke(Command(resume={"action": "upload", "paths": [str(sept)]}), cfg("gap"))
    assert "__interrupt__" not in out
    assert out["gaps"]["missing_months"] == [] and out["gaps"]["balance_breaks"] == []


def test_user_can_continue_without_missing_month(repo, tmp_path):
    files = make_statements(tmp_path, MONTHS, skip=[(2026, 9)])
    g, out = run(repo, demo_form(), files.values(), thread="cont")
    out = g.invoke(Command(resume={"action": "continue"}), cfg("cont"))
    assert out["status"] == "ready"
    assert any("missing statements" in w for w in out["warnings"])


def test_overlapping_uploads_do_not_double_count(repo, tmp_path):
    files = make_statements(tmp_path, MONTHS)
    _, _ = run(repo, demo_form(), files.values(), thread="a")
    n1 = len(repo.get_transactions(UID))
    # same rows arrive again in a differently-named file (different file hash, same transactions)
    dup = tmp_path / "copy.csv"
    dup.write_text(files[(2026, 8)].read_text().replace("\n", "\r\n"))
    g = build_acquisition_graph(repo, delete_raw_files=False)
    g.invoke({"user_id": UID, "form_data": demo_form(), "statement_paths": [str(dup)]}, cfg("b"))
    assert len(repo.get_transactions(UID)) == n1


def test_raw_files_deleted_after_parsing(repo, tmp_path):
    files = make_statements(tmp_path, [(2026, 8)])
    repo.record_consent(UID)
    g = build_acquisition_graph(repo)                          # default delete_raw_files=True
    g.invoke({"user_id": UID, "form_data": demo_form(), "statement_paths": [str(files[(2026, 8)])]}, cfg("d"))
    assert not files[(2026, 8)].exists()


def test_bad_file_does_not_crash_the_run(repo, tmp_path):
    bad = tmp_path / "notes.txt"
    bad.write_text("hello")
    _, out = run(repo, demo_form(), [bad])
    assert out["status"] == "ready"
    assert any("notes.txt" in w for w in out["warnings"])


def test_minimal_new_earner_form_without_statements(repo):
    form = {"name": "Riya", "city": "Pune", "monthly_salary": 30000, "earning_start_date": "2026-08-01",
            "expenses": [{"label": "rent", "amount_monthly": 9000}, {"label": "outside food", "amount_monthly": 2500}]}
    _, out = run(repo, form, [])
    assert out["status"] == "ready" and out["is_new_earner"] and out["persona"]["name"] == "Newcomer"
    assert out["next_agent"] == "wellness.new_earner_setup"
    assert any("Upload your statements" in m for m in out["messages"])


def test_no_start_date_and_no_data_is_unclassified_not_newcomer(repo):
    form = {"name": "X", "city": "Y", "monthly_salary": 50000}
    _, out = run(repo, form, [])
    assert out["persona"]["name"] == "Unclassified" and not out["is_new_earner"]


def test_salary_mismatch_warning(repo, tmp_path):
    form = demo_form()
    form["monthly_salary"] = 80000                             # statements show 60,000 credits
    files = make_statements(tmp_path, MONTHS)
    _, out = run(repo, form, files.values())
    assert any("salary credits" in w for w in out["warnings"])


def test_insurance_paid_via_salary_not_counted_as_extra_outflow(repo):
    _, out = run(repo, demo_form(), [])
    p = out["financial_profile"]
    assert p["insurance_self_paid_monthly"] == 1000.0          # only the self-paid health policy (12,000/12)
    assert p["insurance_coverage"] == {"health": 1, "parents_health": 1, "vehicle": 1}
    assert any("both ways" in n for n in p["insurance_notes"])


def test_loan_line_not_double_counted_in_fixed_total(repo):
    form = demo_form()
    form["expenses"].append({"label": "phone emi", "amount_monthly": 4500})
    _, out = run(repo, form, [])
    assert out["financial_profile"]["fixed_total"] == 22900.0  # emi line ignored because loans are listed
    assert out["financial_profile"]["emi_total"] == 4500.0


def test_classification_rules_and_llm_fallback():
    assert classify_expense_label("rent") == ("fixed", "rule")
    assert classify_expense_label("outside food") == ("flexible", "rule")
    assert classify_expense_label("pet care") == ("flexible", "default")

    class Res:  type = "fixed"
    class Structured:
        def invoke(self, _): return Res()
    class FakeLLM:
        def with_structured_output(self, _): return Structured()
    assert classify_expense_label("pet care", FakeLLM()) == ("fixed", "llm")
    assert label_category("outside food") == "food_outside" and label_category("movies") == "entertainment"


def test_user_given_type_is_respected(repo):
    form = demo_form()
    form["expenses"] = [{"label": "rent", "amount_monthly": 10000, "type": "flexible"}]
    _, out = run(repo, form, [])
    assert out["expenses"][0]["type"] == "flexible" and out["expenses"][0]["type_source"] == "user"


def test_keyword_boundaries():
    from disha.ingestion import categorize
    assert categorize("LIC PREMIUM PAYMENT", False)[0] == "insurance"     # 'emi' inside 'premium' must not match
    assert categorize("EMI-BAJAJ FINSERV", False)[0] == "loan_emi"
    assert categorize("CURRENT ACCOUNT FEE", False)[0] == "other"          # 'rent' inside 'current' must not match
    assert label_category("phone emi") == "loan_emi" and label_category("premium") == "insurance"


def test_masking_and_gap_detection(tmp_path):
    assert mask_numbers("UPI/123456789012/pay") == "UPI/XXXXXXXX9012/pay"
    files = make_statements(tmp_path, MONTHS, skip=[(2026, 9)])
    import pandas as pd
    df = pd.concat([parse_statement(p) for p in files.values()])
    tx = df.rename(columns={"date": "txn_date"}).sort_values("txn_date", kind="stable").reset_index(drop=True)
    gaps = find_gaps(tx)
    assert gaps["missing_months"] == ["2026-09"] and len(gaps["balance_breaks"]) >= 1


def test_delete_my_data(repo, tmp_path):
    files = make_statements(tmp_path, [(2026, 8)])
    run(repo, demo_form(), files.values())
    repo.delete_user(UID)
    assert repo.get_profile(UID) is None and repo.get_transactions(UID).empty and not repo.has_consent(UID)
