import json
"""make_repo(): SQLite in memory by default; a throwaway PostgreSQL schema when DISHA_TEST_DSN is set.

    DISHA_TEST_DSN=postgresql://postgres@localhost:5433/disha pytest -q
"""
import os
import uuid

from disha.db import Repo


def dsn_for_tests() -> str:
    dsn = os.getenv("DISHA_TEST_DSN")
    if not dsn:
        return ":memory:"
    import psycopg
    schema = "t_" + uuid.uuid4().hex[:10]
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {schema}")
    sep = "&" if "?" in dsn else "?"
    return f"{dsn}{sep}options=-csearch_path%3D{schema}"


def make_repo() -> Repo:
    return Repo(dsn_for_tests(), pool_size=4)


def scripted_openai(monkeypatch, *replies):
    from disha.advisor import Advisor
    queue = list(replies)

    def fake(self, messages, tools):
        r = queue.pop(0)
        if isinstance(r, str):
            return {"role": "assistant", "content": r}
        name, args = r
        return {"role": "assistant", "content": None, "tool_calls": [
            {"id": f"c{len(queue)}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
    monkeypatch.setattr(Advisor, "_openai", fake)
    return queue
