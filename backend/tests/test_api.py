import io
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from tests.helpers import dsn_for_tests  # noqa: E402
os.environ["DATABASE_URL"] = dsn_for_tests()

from fastapi.testclient import TestClient  # noqa: E402

from disha.api import app  # noqa: E402
from disha.synthetic import demo_form, make_statements  # noqa: E402

MONTHS = [(2026, 7), (2026, 8), (2026, 9), (2026, 10)]
client = TestClient(app)


def upload(paths):
    return [("files", (p.name, io.BytesIO(p.read_bytes()), "text/csv")) for p in paths]


def test_full_flow_over_http(tmp_path):
    uid = "api-user"
    files = make_statements(tmp_path, MONTHS, skip=[(2026, 9)])

    # 1. no consent -> blocked
    r = client.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())})
    assert r.json()["status"] == "blocked"

    # 2. consent, then start with September missing -> the agent asks a question
    assert client.post("/consent", data={"user_id": uid}).status_code == 200
    r = client.post("/onboarding/start", data={"user_id": uid, "form": json.dumps(demo_form())},
                    files=upload(files.values())).json()
    assert r["status"] == "needs_input" and r["question"]["missing_months"] == ["2026-09"]

    # 3. answer by uploading September -> ready
    sept = make_statements(tmp_path, MONTHS)[(2026, 9)]
    r = client.post("/onboarding/resume", data={"thread_id": r["thread_id"], "action": "upload"},
                    files=upload([sept])).json()
    assert r["status"] == "ready" and r["result"]["profile"]["ready"] is True

    # 4. profile can be read back; delete works
    p = client.get(f"/profile/{uid}").json()
    assert p["persona"] and p["profile"]["income"] == 60000
    assert client.delete(f"/me/{uid}").json() == {"deleted": True}
    assert client.get(f"/profile/{uid}").status_code == 404


def test_rejects_bad_file_type_and_bad_json():
    client.post("/consent", data={"user_id": "x"})
    r = client.post("/onboarding/start", data={"user_id": "x", "form": json.dumps(demo_form())},
                    files=[("files", ("a.docx", io.BytesIO(b"PK"), "application/octet-stream"))])
    assert r.status_code == 400
    assert client.post("/onboarding/start", data={"user_id": "x", "form": "{bad"}).status_code == 400


def test_invalid_form_returns_errors():
    client.post("/consent", data={"user_id": "y"})
    bad = demo_form()
    bad["monthly_salary"] = 0
    r = client.post("/onboarding/start", data={"user_id": "y", "form": json.dumps(bad)}).json()
    assert r["status"] == "invalid" and any("monthly_salary" in e for e in r["errors"])
