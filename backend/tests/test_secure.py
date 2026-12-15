import io
import json
import os
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tests.helpers import make_repo, scripted_openai  # noqa: E402
from disha.api import create_router  # noqa: E402
from disha.synthetic import demo_form, make_statements  # noqa: E402

MONTHS = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]


def make_client():
    repo = make_repo()
    app = FastAPI()
    app.include_router(create_router(repo=repo, require_auth=True))
    return TestClient(app), repo


def signup(c, email="a@x.com", name="A"):
    r = c.post("/auth/signup", json={"email": email, "password": "password1", "name": name})
    assert r.status_code == 200, r.text
    d = r.json()
    return d["user"]["id"], {"Authorization": f"Bearer {d['token']}"}


def test_requires_login_and_isolates_users(tmp_path):
    c, repo = make_client()
    assert c.get("/health").status_code == 200
    assert c.get("/goals/someone").status_code == 401
    a, ha = signup(c, "a@x.com")
    b, hb = signup(c, "b@x.com", "B")
    assert c.get(f"/goals/{a}", headers=ha).status_code == 200
    assert c.get(f"/goals/{a}", headers=hb).status_code == 403
    assert c.post("/ask", json={"user_id": a, "message": "hi"}, headers=hb).status_code == 403
    assert c.get("/auth/me", headers=ha).json()["email"] == "a@x.com"
    assert c.post("/auth/signup", json={"email": "a@x.com", "password": "password1", "name": "A"}).status_code == 409
    assert c.post("/auth/login", json={"email": "a@x.com", "password": "wrong-pass"}).status_code == 401
    assert c.post("/auth/login", json={"email": "a@x.com", "password": "password1"}).status_code == 200
    assert c.post("/auth/change-password", json={"current_password": "wrong", "new_password": "password2"}, headers=ha).status_code == 400
    assert c.post("/auth/change-password", json={"current_password": "password1", "new_password": "password2"}, headers=ha).status_code == 200
    assert c.post("/auth/login", json={"email": "a@x.com", "password": "password2"}).status_code == 200
    fp = c.post("/auth/forgot-password", json={"email": "a@x.com"})
    assert fp.status_code == 200 and fp.json()["dev_code"]
    assert c.post("/auth/reset-password", json={"email": "a@x.com", "code": "000000", "new_password": "password3"}).status_code == 400
    assert c.post("/auth/reset-password", json={"email": "a@x.com", "code": fp.json()["dev_code"], "new_password": "password3"}).status_code == 200
    assert c.post("/auth/login", json={"email": "a@x.com", "password": "password3"}).status_code == 200


def test_full_flow_chat_knowledge_and_delete(tmp_path, monkeypatch):
    c, repo = make_client()
    uid, h = signup(c)
    c.post("/consent", data={"user_id": uid}, headers=h)
    files = make_statements(tmp_path, MONTHS)
    up = [("files", (p.name, io.BytesIO(p.read_bytes()), "text/csv")) for p in files.values()]
    r = c.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())}, files=up, headers=h).json()
    assert r["status"] == "ready"
    assert c.post("/onboarding/resume", data={"thread_id": "other-user-1", "action": "continue"}, headers=h).status_code == 403
    run = c.post("/pipeline/run", json={"user_id": uid}, headers=h).json()
    assert run["errors"] == {}
    d = c.get(f"/dashboard/{uid}", headers=h).json()
    assert d["onboarded"] and d["health"] and d["statements"] == 4
    assert len(c.get(f"/transactions/{uid}?month=2026-10", headers=h).json()) > 10
    scripted_openai(monkeypatch, ("knowledge_search", {"query": "emergency fund"}), "An emergency fund is money kept for surprises.",
                    ("plan_salary_hike", {"new_monthly_salary": 80000}), "Plan ready.")
    ans = c.post("/ask", json={"user_id": uid, "message": "what is an emergency fund?"}, headers=h).json()
    assert ans["intent"] == "advisor" and "emergency" in ans["answer"].lower()
    c.post("/ask", json={"user_id": uid, "message": "I got a hike, my salary is now 80000"}, headers=h)
    chat = c.get(f"/chat/{uid}", headers=h).json()
    assert [m["role"] for m in chat] == ["user", "assistant", "user", "assistant"]
    pending = c.get(f"/plans/{uid}?status=proposed", headers=h).json()
    assert pending
    assert c.post(f"/plans/{pending[0]['id']}/decline", headers=h).json() == {"declined": True}
    assert c.get(f"/audit/{uid}", headers=h).json()
    assert c.delete(f"/me/{uid}", headers=h).json() == {"deleted": True}
    assert c.get(f"/goals/{uid}", headers=h).status_code == 401
    assert repo.get_user(uid) is None and repo.list_chat(uid) == []


def test_rate_limit_in_postgres():
    repo = make_repo()
    results = [repo.rate_hit("k", 3, 60)[0] for _ in range(5)]
    assert results == [True, True, True, False, False]


def test_knowledge_search():
    c, repo = make_client()
    hits = repo.search_chunks("how does an EMI work and what is reducing balance", 2)
    assert hits and hits[0]["slug"] == "emi"


def test_pdf_statement(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table
    from disha.ingestion import parse_statement
    rows = [["Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["01-10-2026", "NEFT SALARY ACME", "", "60,000.00", "100,000.00"],
            ["05-10-2026", "UPI LANDLORD RENT", "15,000.00", "", "85,000.00"],
            ["06-10-2026", "SWIGGY ORDER", "700.00", "", "84,300.00"]]
    p = tmp_path / "s.pdf"
    SimpleDocTemplate(str(p), pagesize=A4).build([Table(rows, style=[("GRID", (0, 0), (-1, -1), 0.5, (0, 0, 0))])])
    df = parse_statement(p)
    assert len(df) == 3 and df["credit"].sum() == 60000 and set(df["category"]) == {"salary", "rent", "food_outside"}
