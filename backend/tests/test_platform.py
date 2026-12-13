import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from fastapi import FastAPI
from fastapi.testclient import TestClient

from disha.api import create_router
from disha.ingestion import parse_statement
from disha.synthetic import demo_form, make_statements
from tests.helpers import make_repo, scripted_openai

MONTHS = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]


def make_client():
    repo = make_repo()
    app = FastAPI()
    app.include_router(create_router(repo=repo, require_auth=True))
    return TestClient(app), repo


def signup(c, email="a@x.com"):
    r = c.post("/auth/signup", json={"email": email, "password": "password123", "name": "Abhay"})
    assert r.status_code == 200, r.text
    d = r.json()
    return d["user"]["id"], {"Authorization": f"Bearer {d['token']}"}


def files(paths):
    return [("files", (p.name, io.BytesIO(p.read_bytes()), "text/csv")) for p in paths]


def test_auth_required_and_ownership():
    c, _ = make_client()
    assert c.get("/profile/anyone").status_code == 401
    a, ha = signup(c, "a@x.com")
    b, hb = signup(c, "b@x.com")
    assert c.get(f"/goals/{a}", headers=ha).status_code == 200
    assert c.get(f"/goals/{a}", headers=hb).status_code == 403
    assert c.post("/ask", json={"user_id": a, "message": "hi"}, headers=hb).status_code == 403
    assert c.post("/auth/login", json={"email": "a@x.com", "password": "wrong-pass"}).status_code == 401
    assert c.post("/auth/login", json={"email": "a@x.com", "password": "password123"}).status_code == 200
    assert c.post("/auth/signup", json={"email": "a@x.com", "password": "password123", "name": "x"}).status_code == 409
    me = c.get("/auth/me", headers=ha).json()
    assert me["id"] == a and me["onboarded"] is False


def test_full_flow_chat_memory_and_delete(tmp_path, monkeypatch):
    c, repo = make_client()
    uid, h = signup(c)
    c.post("/consent", data={"user_id": uid}, headers=h)
    sts = make_statements(tmp_path, MONTHS)
    r = c.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())}, files=files(sts.values()), headers=h).json()
    assert r["status"] == "ready"
    assert c.post("/onboarding/resume", data={"thread_id": "someone-else-1", "action": "continue"}, headers=h).status_code == 403
    assert c.post("/pipeline/run", json={"user_id": uid}, headers=h).json()["errors"] == {}
    dash = c.get(f"/dashboard/{uid}", headers=h).json()
    assert dash["onboarded"] and dash["health"] and dash["statements"] == 4
    assert len(c.get(f"/transactions/{uid}?month=2026-10", headers=h).json()) > 10
    scripted_openai(monkeypatch, ("plan_salary_hike", {"new_monthly_salary": 80000}), "Here is how to use the extra money.")
    ans = c.post("/ask", json={"user_id": uid, "message": "I got a hike, my new salary is 80000"}, headers=h).json()
    assert ans["plan_id"]
    pl = c.get(f"/plans/{uid}?status=proposed", headers=h).json()
    assert any(p["id"] == ans["plan_id"] for p in pl)
    assert c.post(f"/plans/{ans['plan_id']}/accept", json={}, headers=h).json()["accepted"]
    hist = c.get(f"/chat/{uid}", headers=h).json()
    assert [m["role"] for m in hist] == ["user", "assistant"]
    assert c.get(f"/audit/{uid}", headers=h).json()
    other, ho = signup(c, "other@x.com")
    assert c.post(f"/plans/{ans['plan_id']}/accept", json={}, headers=ho).status_code == 403
    assert c.delete(f"/me/{uid}", headers=h).json() == {"deleted": True}
    assert repo.get_user(uid) is None and repo.list_chat(uid) == []


def test_knowledge_answer_and_search():
    c, repo = make_client()
    uid, h = signup(c)
    hits = c.get("/knowledge/search?q=what is an emergency fund", headers=h).json()
    assert hits and hits[0]["slug"] == "emergency-fund"
    assert repo.count_chunks() >= 15


def test_rate_limit_counts_in_database():
    repo = make_repo()
    results = [repo.rate_hit("k", 3, 60)[0] for _ in range(5)]
    assert results == [True, True, True, False, False]


def test_pdf_statement(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
    rows = [["Txn Date", "Description", "Debit", "Credit", "Balance"],
            ["01-10-2026", "NEFT-ACME SALARY", "", "60000", "100000"],
            ["05-10-2026", "UPI-LANDLORD RENT", "15000", "", "85000"],
            ["07-10-2026", "SWIGGY ORDER", "700", "", "84300"]]
    p = tmp_path / "s.pdf"
    SimpleDocTemplate(str(p), pagesize=A4).build([Table(rows, style=TableStyle([('GRID', (0, 0), (-1, -1), 0.5, (0, 0, 0))]))])
    df = parse_statement(p)
    assert len(df) == 3 and set(df["category"]) == {"salary", "rent", "food_outside"}
