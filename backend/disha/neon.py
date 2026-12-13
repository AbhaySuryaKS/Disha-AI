from __future__ import annotations

import os
import re

import httpx

API = "https://console.neon.tech/api/v2"


def resolve_database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    key = os.getenv("NEON_API_KEY", "").strip()
    if url or not key:
        return url
    h = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    with httpx.Client(timeout=20, headers=h) as c:
        projects = c.get(f"{API}/projects").raise_for_status().json()["projects"]
        want = os.getenv("NEON_PROJECT_ID")
        project = next((p for p in projects if p["id"] == want), None) if want else (projects[0] if projects else None)
        if not project:
            raise RuntimeError("NEON_API_KEY works but no Neon project was found.")
        pid = project["id"]
        dbs = c.get(f"{API}/projects/{pid}/branches").raise_for_status().json()["branches"]
        branch = next((b for b in dbs if b.get("default")), dbs[0])
        db = c.get(f"{API}/projects/{pid}/branches/{branch['id']}/databases").raise_for_status().json()["databases"][0]
        role = c.get(f"{API}/projects/{pid}/branches/{branch['id']}/roles").raise_for_status().json()["roles"][0]["name"]
        r = c.get(f"{API}/projects/{pid}/connection_uri", params={"database_name": db["name"], "role_name": role, "pooled": "false"})
        uri = r.raise_for_status().json()["uri"]
    os.environ["DATABASE_URL"] = uri
    return uri


import socket
import time
from urllib.parse import urlparse

_INT, _FLOAT = {20, 21, 23, 26}, {700, 701, 1700}


def reachable_tcp(url: str, timeout: float = 4.0) -> bool:
    u = urlparse(url)
    try:
        socket.create_connection((u.hostname, u.port or 5432), timeout=timeout).close()
        return True
    except OSError:
        return False


def _cast(v, oid):
    if v is None:
        return None
    if oid == 16:
        return v in ("t", "true", True)
    if oid in _INT:
        return int(v)
    if oid in _FLOAT:
        return float(v)
    return v


class HttpCursor:
    """The cursor calls db._Tx makes, served over Neon's HTTPS SQL endpoint (port 443) for networks that block 5432.
    Reads run at once. Writes are held and sent as one transaction when the block ends or a read needs them."""

    def __init__(self, client: "NeonHttp"):
        self.c = client
        self.pending: list[tuple[str, list]] = []
        self.rows: list[dict] = []
        self.rowcount = -1

    @staticmethod
    def _numbered(sql: str) -> str:
        n = 0

        def sub(_):
            nonlocal n
            n += 1
            return f"${n}"
        return re.sub(r"%s", sub, sql)

    def execute(self, sql: str, args=()):
        q = (self._numbered(sql), [None if a is None else (a if isinstance(a, (bool, int, float, str)) else str(a)) for a in args])
        head = sql.lstrip()[:6].upper()
        if head.startswith(("SELECT", "WITH")):
            self.flush()
            self.rows = self.c.run([q])[0]
        elif "RETURNING" in sql.upper():
            batch, self.pending = self.pending + [q], []
            self.rows = self.c.run(batch)[-1]
        else:
            self.pending.append(q)
            self.rows = []

    def flush(self):
        if self.pending:
            batch, self.pending = self.pending, []
            self.c.run(batch)

    def discard(self):
        self.pending = []

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


class NeonHttp:
    def __init__(self, dsn: str):
        u = urlparse(dsn)
        self.url = f"https://{u.hostname}/sql"
        self.headers = {"Neon-Connection-String": dsn, "Content-Type": "application/json", "Neon-Raw-Text-Output": "true",
                        "Neon-Batch-Isolation-Level": "ReadCommitted"}
        self.client = httpx.Client(timeout=30)

    def _post(self, body):
        last = None
        for attempt in range(4):
            try:
                r = self.client.post(self.url, headers=self.headers, json=body)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                last = e
                time.sleep(min(2 ** attempt, 6))
                continue
            if r.status_code in (502, 503, 504):
                last = RuntimeError(f"Neon returned {r.status_code}")
                time.sleep(min(2 ** attempt, 6))
                continue
            if r.status_code != 200:
                try:
                    msg = r.json().get("message", r.text)
                except ValueError:
                    msg = r.text
                raise RuntimeError(f"Neon rejected the query: {str(msg)[:300]}")
            return r.json()
        raise RuntimeError(f"Could not reach Neon over HTTPS: {last}")

    def run(self, queries: list[tuple[str, list]]) -> list[list[dict]]:
        if len(queries) == 1:
            res = [self._post({"query": queries[0][0], "params": queries[0][1]})]
        else:
            res = self._post({"queries": [{"query": q, "params": p} for q, p in queries]})["results"]
        out = []
        for r in res:
            oids = [f["dataTypeID"] for f in r.get("fields", [])]
            names = [f["name"] for f in r.get("fields", [])]
            rows = []
            for row in r.get("rows", []):
                vals = list(row.values()) if isinstance(row, dict) else row
                rows.append({n: _cast(v, o) for n, v, o in zip(names, vals, oids)})
            out.append(rows)
        return out
