"""Report features: adoption timeline, remembered category corrections, salary change, thresholds, month summary."""
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tests.helpers import dsn_for_tests  # noqa: E402
os.environ["DATABASE_URL"] = dsn_for_tests()

from fastapi.testclient import TestClient  # noqa: E402

from disha.api import app  # noqa: E402
from disha.synthetic import demo_form, make_statements  # noqa: E402

client = TestClient(app)


def _boot(tmp_path, uid):
    client.post("/consent", data={"user_id": uid})
    sts = make_statements(tmp_path, [(2026, 7), (2026, 8), (2026, 9)])
    files = [("files", (p.name, io.BytesIO(p.read_bytes()), "text/csv")) for p in sts.values()]
    assert client.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())}, files=files).json()["status"] == "ready"


def test_timeline_thresholds_summary_salary_and_correction(tmp_path):
    uid = "rf-user"
    _boot(tmp_path, uid)

    t = client.get(f"/engagement/timeline/{uid}").json()
    assert t["total"] == 6 and [s["key"] for s in t["steps"]] == ["goals", "rd", "autopay", "sip", "insurance", "credit"]
    assert all(s["status"] in ("done", "due", "upcoming") for s in t["steps"]) and t["next"]

    th = client.get("/config/thresholds").json()
    assert {x["key"] for x in th} >= {"safe_to_save", "emi_ratio", "ef_target"}

    s = client.get(f"/wellness/summary/{uid}").json()
    assert s["months"] == ["2026-07", "2026-08", "2026-09"] and s["month"] == "2026-09"
    assert s["by_category"] and len(s["trend"]) == 3
    assert client.get(f"/wellness/summary/{uid}", params={"month": "2026-08"}).json()["month"] == "2026-08"

    d = client.get(f"/dashboard/{uid}").json()
    assert d["last_statement"] == "2026-09" and d["adoption"]["total"] == 6

    r = client.post("/profile/salary", json={"user_id": uid, "amount": 80000, "effective_from": "2026-10-01"}).json()
    assert r["new"] == 80000 and r["history"][-1]["amount"] == 80000

    tx = next(x for x in client.get(f"/transactions/{uid}", params={"limit": 500}).json() if x["debit"] and x["category"] not in ("entertainment", "salary"))
    fix = client.post(f"/transactions/{tx['id']}/category", json={"user_id": uid, "category": "entertainment"}).json()
    assert fix["updated"] >= 1 and fix["category"] == "entertainment"
    assert client.post(f"/transactions/{tx['id']}/category", json={"user_id": uid, "category": "nonsense"}).status_code == 400
    assert client.post("/transactions/99999999/category", json={"user_id": uid, "category": "travel"}).status_code == 404
