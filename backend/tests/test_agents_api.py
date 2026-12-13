import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tests.helpers import dsn_for_tests  # noqa: E402
os.environ["DATABASE_URL"] = dsn_for_tests()
os.environ["DISHA_JOB_TOKEN"] = "secret-token"

from fastapi.testclient import TestClient  # noqa: E402

from disha.api import app  # noqa: E402
from disha.synthetic import demo_form, make_statements  # noqa: E402

client = TestClient(app)
M = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]
UID = "api345"


def files(paths):
    return [("files", (p.name, io.BytesIO(p.read_bytes()), "text/csv")) for p in paths]


def test_agents_3_4_5_over_http(tmp_path, monkeypatch):
    client.post("/consent", data={"user_id": UID})
    sts = make_statements(tmp_path / "a", M, overrides={(2026, 10): {"extra": [(9, "APOLLO HOSPITAL", 45000), (20, "UPI-QUICKPAY", 2), (21, "UPI-QUICKPAY", 9000)]}})
    r = client.post("/onboarding/start", data={"user_id": UID, "form": json.dumps(demo_form())}, files=files(sts.values())).json()
    assert r["status"] == "ready"

    # --- one call after the upload runs every agent
    run = client.post("/pipeline/run", json={"user_id": UID}).json()
    assert run["errors"] == {} and set(run["steps"]) == {"fraud_scan", "life_detect", "wellness_monthly", "engagement"}
    assert run["steps"]["fraud_scan"]["by_severity"]["high"] >= 1 and run["steps"]["life_detect"]["new"] >= 1

    # --- Agent 3
    alerts = client.get(f"/fraud/alerts/{UID}").json()
    high = next(a for a in alerts if a["severity"] == "high")
    assert client.post(f"/fraud/alerts/{high['id']}/resolve", json={"user_id": "someone-else", "was_me": True}).status_code == 404
    res = client.post(f"/fraud/alerts/{high['id']}/resolve", json={"user_id": UID, "was_me": False}).json()
    assert res["status"] == "reported_not_me" and any("1930" in s for s in res["next_steps"])
    t = client.post("/trust/check", json={"user_id": UID, "description": "Guaranteed 4% per week, refer friends", "url": "http://sebi-gov-invest.xyz"}).json()
    assert t["verdict"] == "likely_scam" and t["alternatives"] and t["how_to_verify"]
    assert len(client.get(f"/trust/checks/{UID}").json()) == 1
    from tests.helpers import scripted_openai
    scripted_openai(monkeypatch, ("check_scheme", {"description": "coin at newcoin.xyz doubles your money"}), "Looks like a scam. Report at 1930.")
    chat = client.post("/ask", json={"user_id": UID, "message": "is the coin at newcoin.xyz legit? doubles your money"}).json()
    assert chat["intent"] == "advisor" and "1930" in chat["answer"] and chat["result"]["type"] == "trust"

    # --- Agent 4
    events = client.get(f"/life/events/{UID}").json()
    em = next(e for e in events if e["type"] == "emergency")
    assert client.post(f"/life/events/{em['id']}/confirm", json={"user_id": "someone-else"}).status_code == 400
    c = client.post(f"/life/events/{em['id']}/confirm", json={"user_id": UID, "answers": {"funded_from": "emergency_fund"}}).json()
    assert c["plan_id"] and client.post(f"/plans/{c['plan_id']}/accept", json={"option": "gentle"}).json()["type"] == "recovery"
    d = client.post("/life/declare", json={"user_id": UID, "message": "I lost my job"}).json()
    assert d["result"]["kind"] == "job_loss" and client.post(f"/plans/{d['plan_id']}/accept", json={}).json()["type"] == "job_loss"
    g = client.post("/life/declare", json={"user_id": UID, "message": "I'm getting married in 12 months, it will cost 2 lakh"}).json()
    assert client.post(f"/plans/{g['plan_id']}/accept", json={}).json()["type"] == "goal_event"
    assert client.get(f"/goals/{UID}").json()[0]["name"] == "marriage"

    # --- Agent 5
    notes = client.get(f"/notifications/{UID}?status=unread").json()
    assert notes and all(n["status"] == "unread" for n in notes)
    assert client.post(f"/notifications/{notes[0]['id']}/read", json={"user_id": "someone-else", "message": ""}).status_code == 404
    assert client.post(f"/notifications/{notes[0]['id']}/read", json={"user_id": UID, "message": ""}).json() == {"ok": True}
    assert client.put(f"/settings/{UID}", json={"max_per_week": 2}).json()["max_per_week"] == 2
    assert client.get(f"/settings/{UID}").json()["nudges"] is True

    # --- daily job needs its token
    assert client.post("/jobs/daily").status_code == 403
    assert client.post("/jobs/daily", headers={"X-Job-Token": "wrong"}).status_code == 403
    job = client.post("/jobs/daily", headers={"X-Job-Token": "secret-token"}).json()
    assert job.get("users", 0) >= 1 and job.get("errors") == {}

    # --- delete everything
    assert client.delete(f"/me/{UID}").json() == {"deleted": True}
    assert client.get(f"/notifications/{UID}").json() == [] and client.get(f"/goals/{UID}").json() == []


def test_ask_without_openai_key_says_so(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    r = client.post("/ask", json={"user_id": "nokey1", "message": "hello"})
    assert r.status_code == 503 and "OPENAI_API_KEY" in r.json()["detail"]
