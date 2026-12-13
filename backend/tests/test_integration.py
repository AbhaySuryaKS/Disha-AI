"""What matters when you plug DISHA into your own backend: mounting, restarts, and PostgreSQL behaviour."""
import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from langgraph.types import Command

from disha.api import create_router
from disha.db import Repo, make_checkpointer
from disha.graph import build_acquisition_graph
from disha.synthetic import demo_form, make_statements
from tests.helpers import dsn_for_tests, make_repo

MONTHS = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]


def test_router_mounts_inside_an_existing_backend(tmp_path):
    """Your own FastAPI app keeps its routes; DISHA lives under a prefix. Nothing global is touched."""
    repo = make_repo()
    mine = FastAPI()

    @mine.get("/health")
    def my_health():
        return {"mine": True}

    mine.include_router(create_router(repo=repo), prefix="/disha")
    c = TestClient(mine)
    assert c.get("/health").json() == {"mine": True}
    assert c.get("/disha/health").json() == {"ok": True}
    c.post("/disha/consent", data={"user_id": "u"})
    assert repo.has_consent("u")
    assert c.get("/disha/notifications/u").json() == []


def test_paused_onboarding_survives_a_server_restart(tmp_path):
    """The graph pauses to ask for a missing statement. A new process (new connections, new graph) must be able to resume it."""
    dsn = dsn_for_tests()
    repo1 = Repo(dsn)
    repo1.record_consent("restart")
    files = make_statements(tmp_path, MONTHS, skip=[(2026, 9)])
    cfg = {"configurable": {"thread_id": "restart-1"}}
    g1 = build_acquisition_graph(repo1, delete_raw_files=False, checkpointer=make_checkpointer(dsn))
    out = g1.invoke({"user_id": "restart", "form_data": demo_form(), "statement_paths": [str(p) for p in files.values()]}, cfg)
    assert out["__interrupt__"][0].value["missing_months"] == ["2026-09"]
    del g1                                                                          # "the server restarts"
    if repo1.pg:
        repo2 = Repo(dsn)                                                           # fresh pool
        saver2 = make_checkpointer(dsn)                                             # fresh checkpointer, same tables
        g2 = build_acquisition_graph(repo2, delete_raw_files=False, checkpointer=saver2)
        out2 = g2.invoke(Command(resume={"action": "continue"}), cfg)
        assert out2["status"] == "ready" and "2026-09" in out2["gaps"]["missing_months"]
    else:
        pytest.skip("restart survival is a PostgreSQL feature here (in-memory checkpointer on SQLite)")


@pytest.mark.skipif(not os.getenv("DISHA_TEST_DSN"), reason="PostgreSQL only")
def test_postgres_schema_types_and_indexes():
    repo = make_repo()
    with repo.tx() as t:
        cols = {r["column_name"]: r["data_type"] for r in t.all(
            "SELECT column_name, data_type FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='profiles'")}
        idx = {r["indexname"] for r in t.all("SELECT indexname FROM pg_indexes WHERE schemaname=current_schema()")}
    assert cols["form_json"] == "jsonb" and cols["profile_json"] == "jsonb"
    assert {"ix_txn_user_date", "ix_events_user", "ix_notif_user"} <= idx


@pytest.mark.skipif(not os.getenv("DISHA_TEST_DSN"), reason="PostgreSQL only")
def test_postgres_json_can_be_queried_in_sql():
    """Because the JSON columns are JSONB, you can also query them directly (reports, admin tools)."""
    repo = make_repo()
    repo.add_plan("u", "hike", {"x": 1}, {"decision": "plan", "delta": 15000})
    with repo.tx() as t:
        r = t.one("SELECT (result_json->>'delta')::float AS delta FROM plans WHERE user_id=?", ("u",))
    assert r["delta"] == 15000.0


def test_concurrent_writers_do_not_corrupt_the_statement_dedupe(tmp_path):
    """Two uploads of the same file at once must not double-count rows (unique key + one transaction)."""
    import threading
    from disha.ingestion import file_sha256, parse_statement
    repo = make_repo()
    p = list(make_statements(tmp_path, [(2026, 7)]).values())[0]
    df = parse_statement(p)
    results = []

    def upload():
        try:
            results.append(repo.add_statement("c", p.name, file_sha256(p), df))
        except Exception as e:                                                     # the second statement row is rejected by UNIQUE(user, hash)
            results.append(e)

    ts = [threading.Thread(target=upload) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(repo.get_transactions("c")) == len(df)
    assert sum(1 for r in results if isinstance(r, tuple)) == 1
