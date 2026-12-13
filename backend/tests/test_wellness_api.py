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
M = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]


def files(paths):
    return [("files", (p.name, io.BytesIO(p.read_bytes()), "text/csv")) for p in paths]


def test_wellness_over_http(tmp_path, monkeypatch):
    uid = "http-user"
    assert client.post("/wellness/run", json={"user_id": "ghost"}).json()["status"] == "no_profile"

    client.post("/consent", data={"user_id": uid})
    sts = make_statements(tmp_path / "a", M[:3])
    r = client.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())}, files=files(sts.values())).json()
    assert r["status"] == "ready"

    run = client.post("/wellness/run", json={"user_id": uid}).json()
    assert run["status"] == "ok" and run["run_month"] == "2026-09" and run["health"]["total"] > 0
    plan = client.get(f"/monthly-plan/{uid}/2026-10").json()
    assert plan["savings_target"] > 0

    summary = client.get(f"/wellness/summary/{uid}").json()
    assert summary["metrics"]["income"] == 60000 and summary["active_plan"]["month"] == "2026-10"

    from tests.helpers import scripted_openai
    scripted_openai(monkeypatch, ("plan_salary_hike", {"new_monthly_salary": 75000}), "Put the extra into your emergency fund first.",
                    ("plan_emergency_expense", {"amount": 45000, "funded_from": "emergency_fund"}), "Here is a recovery plan.")
    a = client.post("/ask", json={"user_id": uid, "message": "I got a hike, my salary is now 75k"}).json()
    assert a["intent"] == "advisor" and a["plan_id"] and a["result"]["type"] == "hike"
    assert client.post(f"/plans/{a['plan_id']}/accept", json={}).json()["accepted"] is True
    assert client.post("/plans/9999/accept", json={}).status_code == 404

    e = client.post("/ask", json={"user_id": uid, "message": "I had a hospital bill of 45,000 paid from my emergency fund"}).json()
    assert client.post(f"/plans/{e['plan_id']}/accept", json={"option": "nope"}).status_code == 400
    assert client.post(f"/plans/{e['plan_id']}/accept", json={"option": "gentle"}).json()["type"] == "recovery"

    # October arrives and the plan is ignored -> review says so, user chooses a corrected plan
    oct_file = make_statements(tmp_path / "b", M, overrides={(2026, 10): {"food_scale": 1.8}})[(2026, 10)]
    client.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())}, files=files([oct_file]))
    rv = client.post("/wellness/run", json={"user_id": uid}).json()["review"]
    assert rv["status"] == "missed" and "didn't follow" in rv["message"]
    reviews = client.get(f"/plan-reviews/{uid}").json()
    assert reviews[-1]["month"] == "2026-10" and reviews[-1]["options"]
    opt = list(reviews[-1]["options"])[0]
    assert client.post(f"/plan-reviews/{reviews[-1]['id']}/accept", json={"option": opt}).json()["accepted"] is True
    assert client.post(f"/plan-reviews/{reviews[-1]['id']}/accept", json={}).status_code == 400
