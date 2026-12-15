"""Storage layer. PostgreSQL in production (psycopg 3 + connection pool); SQLite for quick local runs and tests.

    Repo("postgresql://user:pass@localhost:5432/disha")   -> PostgreSQL
    Repo("disha.db") or Repo()                            -> SQLite file / in-memory

Every method is the same on both. SQL is written once with `?` placeholders and translated to `%s` for
PostgreSQL. Dates are stored as ISO text (YYYY-MM-DD) so month filters are plain string prefixes.
Nothing here uses Redis: paused graph runs live in PostgreSQL too (see make_checkpointer), and background
work is a plain cron job (see app/jobs.py).
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
import weakref
from contextlib import contextmanager
from datetime import datetime, timezone

import pandas as pd

from .neon import HttpCursor

# {PK} and {J} are filled per database: identity column / JSONB on PostgreSQL, autoincrement / TEXT on SQLite.
SCHEMA = """
CREATE TABLE IF NOT EXISTS consents(
  id {PK}, user_id TEXT NOT NULL, scope TEXT, version TEXT, granted_at TEXT, revoked_at TEXT);
CREATE TABLE IF NOT EXISTS profiles(
  user_id TEXT PRIMARY KEY, form_json {J}, persona TEXT, persona_reasons {J},
  profile_json {J}, signals_json {J}, updated_at TEXT);
CREATE TABLE IF NOT EXISTS expense_items(
  id {PK}, user_id TEXT NOT NULL, label TEXT, amount_monthly DOUBLE PRECISION,
  type TEXT, type_source TEXT, category TEXT, source TEXT DEFAULT 'user');
CREATE TABLE IF NOT EXISTS statements(
  id {PK}, user_id TEXT NOT NULL, source_name TEXT, file_hash TEXT,
  period_start TEXT, period_end TEXT, rows_total INTEGER, rows_new INTEGER, uploaded_at TEXT,
  UNIQUE(user_id, file_hash));
CREATE TABLE IF NOT EXISTS transactions(
  id {PK}, user_id TEXT NOT NULL, statement_id BIGINT, txn_hash TEXT,
  txn_date TEXT, narration TEXT, debit DOUBLE PRECISION, credit DOUBLE PRECISION, balance DOUBLE PRECISION,
  category TEXT, category_source TEXT, UNIQUE(user_id, txn_hash));
CREATE INDEX IF NOT EXISTS ix_txn_user_date ON transactions(user_id, txn_date);
CREATE TABLE IF NOT EXISTS category_rules(
  id {PK}, user_id TEXT NOT NULL, keyword TEXT, category TEXT, created_at TEXT, UNIQUE(user_id, keyword));
CREATE TABLE IF NOT EXISTS salary_history(
  id {PK}, user_id TEXT NOT NULL, amount DOUBLE PRECISION, effective_from TEXT, source TEXT);
CREATE TABLE IF NOT EXISTS events(
  id {PK}, user_id TEXT NOT NULL, type TEXT, event_date TEXT, amount DOUBLE PRECISION,
  category TEXT, note TEXT, status TEXT DEFAULT 'confirmed', created_at TEXT,
  source TEXT DEFAULT 'user', detail_json {J}, dedupe_key TEXT, UNIQUE(user_id, dedupe_key));
CREATE INDEX IF NOT EXISTS ix_events_user ON events(user_id, event_date);
CREATE TABLE IF NOT EXISTS monthly_plans(
  id {PK}, user_id TEXT NOT NULL, month TEXT, version INTEGER, status TEXT,
  plan_json {J}, source TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_mplans_user_month ON monthly_plans(user_id, month);
CREATE TABLE IF NOT EXISTS plan_reviews(
  id {PK}, user_id TEXT NOT NULL, month TEXT, monthly_plan_id BIGINT, score DOUBLE PRECISION,
  status TEXT, details_json {J}, message TEXT, options_json {J}, accepted_option TEXT,
  streak INTEGER, created_at TEXT, UNIQUE(user_id, month));
CREATE TABLE IF NOT EXISTS plans(
  id {PK}, user_id TEXT NOT NULL, type TEXT, inputs_json {J}, result_json {J}, status TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_plans_user ON plans(user_id, type, status);
CREATE TABLE IF NOT EXISTS registry_entries(
  id {PK}, name TEXT NOT NULL, kind TEXT NOT NULL, regulator TEXT, reg_no TEXT, domains TEXT,
  url TEXT, source_url TEXT, note TEXT, verified_on TEXT, active INTEGER DEFAULT 1, UNIQUE(name, kind));
CREATE TABLE IF NOT EXISTS trust_checks(
  id {PK}, user_id TEXT NOT NULL, query_json {J}, verdict TEXT, risk_score DOUBLE PRECISION,
  result_json {J}, created_at TEXT);
CREATE TABLE IF NOT EXISTS fraud_alerts(
  id {PK}, user_id TEXT NOT NULL, txn_hash TEXT, kind TEXT, severity TEXT, detail_json {J},
  status TEXT DEFAULT 'open', created_at TEXT, UNIQUE(user_id, txn_hash, kind));
CREATE TABLE IF NOT EXISTS narrations(
  id {PK}, user_id TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL, body TEXT, created_at TEXT, UNIQUE(user_id, kind, key));
CREATE TABLE IF NOT EXISTS notifications(
  id {PK}, user_id TEXT NOT NULL, kind TEXT, title TEXT, body TEXT, payload_json {J},
  dedupe_key TEXT, status TEXT DEFAULT 'unread', created_at TEXT, UNIQUE(user_id, dedupe_key));
CREATE INDEX IF NOT EXISTS ix_notif_user ON notifications(user_id, status);
CREATE TABLE IF NOT EXISTS goals(
  id {PK}, user_id TEXT NOT NULL, name TEXT, target_amount DOUBLE PRECISION, target_date TEXT,
  saved_amount DOUBLE PRECISION DEFAULT 0, status TEXT DEFAULT 'active', created_at TEXT);
CREATE TABLE IF NOT EXISTS user_settings(
  user_id TEXT PRIMARY KEY, prefs_json {J}, updated_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id {PK}, user_id TEXT, agent TEXT, action TEXT, detail {J}, created_at TEXT);
CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, name TEXT, password_hash TEXT NOT NULL, created_at TEXT, last_login_at TEXT);
CREATE TABLE IF NOT EXISTS password_resets(
  id {PK}, user_id TEXT NOT NULL, code_hash TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS chat_messages(
  id {PK}, user_id TEXT NOT NULL, role TEXT NOT NULL, content TEXT NOT NULL, intent TEXT, meta_json {J}, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_chat_user ON chat_messages(user_id, id);
CREATE TABLE IF NOT EXISTS rate_limits(
  key TEXT NOT NULL, window_start BIGINT NOT NULL, hits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(key, window_start));
CREATE TABLE IF NOT EXISTS knowledge_chunks(
  id {PK}, slug TEXT NOT NULL UNIQUE, title TEXT, body TEXT NOT NULL, tags TEXT, source TEXT, updated_at TEXT);
"""

PG_EXTRA = [
    "ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS tsv tsvector GENERATED ALWAYS AS "
    "(setweight(to_tsvector('english', coalesce(title,'') || ' ' || coalesce(tags,'')), 'A') || "
    "setweight(to_tsvector('english', coalesce(body,'')), 'B')) STORED",
    "CREATE INDEX IF NOT EXISTS ix_knowledge_tsv ON knowledge_chunks USING GIN(tsv)",
]
PG_VECTOR = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    "ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS embedding vector(1536)",
    "CREATE INDEX IF NOT EXISTS ix_knowledge_embedding ON knowledge_chunks USING hnsw (embedding vector_cosine_ops)",
]

USER_TABLES = ("transactions", "statements", "expense_items", "profiles", "consents", "salary_history", "events",
               "monthly_plans", "plan_reviews", "plans", "trust_checks", "fraud_alerts", "notifications", "goals", "user_settings",
               "chat_messages", "narrations", "category_rules", "password_resets")
JSON_COLS = ("form_json", "persona_reasons", "profile_json", "signals_json")


def schema_sql(postgres: bool) -> str:
    return SCHEMA.replace("{PK}", "BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY" if postgres
                          else "INTEGER PRIMARY KEY AUTOINCREMENT").replace("{J}", "JSONB" if postgres else "TEXT")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _j(v, default=None):
    """JSON column -> Python. PostgreSQL JSONB already comes back parsed; SQLite gives text."""
    if v is None or v == "":
        return default
    return json.loads(v) if isinstance(v, str) else v


def _dump(o) -> str:
    return json.dumps(o, default=str)


class _Tx:
    """One transaction. Same calls on both databases."""

    def __init__(self, cur, pg: bool):
        self.cur, self.pg = cur, pg

    def _sql(self, s: str) -> str:
        return s.replace("?", "%s") if self.pg else s

    def run(self, sql: str, args=()):
        self.cur.execute(self._sql(sql), tuple(args))
        return self

    def all(self, sql: str, args=()) -> list[dict]:
        self.run(sql, args)
        return [dict(r) for r in self.cur.fetchall()]

    def one(self, sql: str, args=()) -> dict | None:
        self.run(sql, args)
        r = self.cur.fetchone()
        return dict(r) if r else None

    def many(self, sql: str, rows) -> None:
        for r in rows:
            self.run(sql, r)

    def insert(self, sql: str, args=()) -> int:
        if self.pg:
            self.run(sql + " RETURNING id", args)
            return self.cur.fetchone()["id"]
        self.run(sql, args)
        return self.cur.lastrowid

    @property
    def rowcount(self) -> int:
        return self.cur.rowcount


class _Extras:
    def create_user(self, user_id, email, name, password_hash):
        with self.tx() as t:
            t.run("INSERT INTO users(id,email,name,password_hash,created_at) VALUES (?,?,?,?,?)",
                  (user_id, email.lower(), name, password_hash, _now()))

    def get_user_by_email(self, email):
        with self.tx() as t:
            return t.one("SELECT * FROM users WHERE email=?", (email.lower(),))

    def get_user(self, user_id):
        with self.tx() as t:
            return t.one("SELECT * FROM users WHERE id=?", (user_id,))

    def touch_login(self, user_id):
        with self.tx() as t:
            t.run("UPDATE users SET last_login_at=? WHERE id=?", (_now(), user_id))

    def update_password(self, user_id: str, password_hash: str) -> None:
        with self.tx() as t:
            t.run("UPDATE users SET password_hash=? WHERE id=?", (password_hash, user_id))

    def create_password_reset(self, user_id: str, code_hash: str, expires_at: str) -> None:
        with self.tx() as t:
            now = _now()
            t.run("UPDATE password_resets SET used_at=? WHERE user_id=? AND used_at IS NULL", (now, user_id))
            t.run("INSERT INTO password_resets(user_id,code_hash,expires_at,created_at) VALUES (?,?,?,?)",
                  (user_id, code_hash, expires_at, now))

    def latest_password_reset(self, user_id: str) -> dict | None:
        with self.tx() as t:
            return t.one(
                "SELECT id,user_id,code_hash,expires_at,used_at,created_at FROM password_resets "
                "WHERE user_id=? AND used_at IS NULL ORDER BY id DESC LIMIT 1",
                (user_id,),
            )

    def mark_password_reset_used(self, reset_id: int) -> None:
        with self.tx() as t:
            t.run("UPDATE password_resets SET used_at=? WHERE id=?", (_now(), reset_id))

    def add_chat(self, user_id, role, content, intent=None, meta=None):
        with self.tx() as t:
            return t.insert("INSERT INTO chat_messages(user_id,role,content,intent,meta_json,created_at) VALUES (?,?,?,?,?,?)",
                            (user_id, role, content, intent, _dump(meta) if meta is not None else None, _now()))

    def list_chat(self, user_id, limit=50, channel=None):
        """channel=None: the Ask-the-CA thread (leaves out the trust and life threads); channel='trust' or 'life': that agent's thread."""
        with self.tx() as t:
            if channel:
                rows = t.all("SELECT id,role,content,intent,meta_json,created_at FROM chat_messages WHERE user_id=? AND intent=? "
                             "ORDER BY id DESC LIMIT ?", (user_id, channel, limit))
            else:
                rows = t.all("SELECT id,role,content,intent,meta_json,created_at FROM chat_messages WHERE user_id=? "
                             "AND (intent IS NULL OR intent NOT IN ('trust','life')) ORDER BY id DESC LIMIT ?", (user_id, limit))
        for r in rows:
            r["meta"] = _j(r.pop("meta_json"), None)
        return rows[::-1]

    def get_narration(self, user_id, kind, key):
        with self.tx() as t:
            r = t.one("SELECT body FROM narrations WHERE user_id=? AND kind=? AND key=?", (user_id, kind, key))
        return r["body"] if r else None

    def save_narration(self, user_id, kind, key, body):
        with self.tx() as t:
            if not t.one("SELECT 1 AS x FROM narrations WHERE user_id=? AND kind=? AND key=?", (user_id, kind, key)):
                t.run("INSERT INTO narrations(user_id,kind,key,body,created_at) VALUES (?,?,?,?,?)", (user_id, kind, key, body, _now()))

    def clear_chat(self, user_id):
        with self.tx() as t:
            t.run("DELETE FROM chat_messages WHERE user_id=?", (user_id,))

    def rate_hit(self, key, limit, window_s):
        now = int(time.time())
        ws = now - now % window_s
        with self.tx() as t:
            r = t.one("INSERT INTO rate_limits(key,window_start,hits) VALUES (?,?,1) "
                      "ON CONFLICT(key,window_start) DO UPDATE SET hits=rate_limits.hits+1 RETURNING hits", (key, ws))
            if now % 50 == 0:
                t.run("DELETE FROM rate_limits WHERE window_start < ?", (now - 86400,))
        hits = int(r["hits"])
        return hits <= limit, max(0, limit - hits), ws + window_s - now

    def upsert_chunks(self, rows):
        with self.tx() as t:
            for r in rows:
                t.run("INSERT INTO knowledge_chunks(slug,title,body,tags,source,updated_at) VALUES (?,?,?,?,?,?) "
                      "ON CONFLICT(slug) DO UPDATE SET title=excluded.title, body=excluded.body, tags=excluded.tags, "
                      "source=excluded.source, updated_at=excluded.updated_at",
                      (r["slug"], r.get("title"), r["body"], r.get("tags", ""), r.get("source", ""), _now()))

    def count_chunks(self):
        with self.tx() as t:
            return int(t.one("SELECT COUNT(*) AS n FROM knowledge_chunks")["n"])

    def chunks_without_embedding(self, limit=100):
        if not self.has_vector:
            return []
        with self.tx() as t:
            return t.all("SELECT slug,title,body FROM knowledge_chunks WHERE embedding IS NULL LIMIT ?", (limit,))

    def set_chunk_embedding(self, slug, vec):
        with self.tx() as t:
            t.run("UPDATE knowledge_chunks SET embedding=?::vector WHERE slug=?", ("[" + ",".join(f"{x:.6f}" for x in vec) + "]", slug))

    STOP = frozenset("a an the is are was were be to of in on for and or but what how why when which who do does can i my me you your it this that "
               "about with from at by as if should would could will explain tell between difference meaning mean define".split())

    def search_chunks(self, query, k=3, vec=None):
        if self.pg and vec is not None and self.has_vector:
            try:
                lit = "[" + ",".join(f"{x:.6f}" for x in vec) + "]"
                with self.tx() as t:
                    rows = t.all("SELECT slug,title,body,source, 1 - (embedding <=> ?::vector) AS score FROM knowledge_chunks "
                                 "WHERE embedding IS NOT NULL ORDER BY embedding <=> ?::vector LIMIT ?", (lit, lit, k))
                if rows:
                    return [r for r in rows if r["score"] >= 0.2]
            except Exception:
                pass
        words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if w not in self.STOP and len(w) > 1]
        if not words:
            return []
        if self.pg:
            sql = ("SELECT slug,title,body,source, ts_rank_cd(tsv, q) AS score FROM knowledge_chunks, "
                   "to_tsquery('english', ?) q WHERE tsv @@ q ORDER BY score DESC LIMIT ?")
            with self.tx() as t:
                rows = t.all(sql, (" & ".join(words), k))
                return rows or t.all(sql, (" | ".join(words), k))
        with self.tx() as t:
            rows = t.all("SELECT slug,title,body,tags,source FROM knowledge_chunks")
        scored = []
        for r in rows:
            text = f"{r['title']} {r['body']} {r['tags']}".lower()
            sc = sum(1 for w in words if w in text)
            if sc:
                scored.append({**{x: r[x] for x in ("slug", "title", "body", "source")}, "score": float(sc)})
        return sorted(scored, key=lambda r: -r["score"])[:k]

    def list_statements(self, user_id):
        with self.tx() as t:
            return t.all("SELECT id,source_name,period_start,period_end,rows_total,rows_new,uploaded_at FROM statements "
                         "WHERE user_id=? ORDER BY period_start, id", (user_id,))

    def list_transactions(self, user_id, month=None, category=None, limit=500, offset=0):
        q, a = "SELECT id,txn_date,narration,debit,credit,balance,category,category_source FROM transactions WHERE user_id=?", [user_id]
        if month:
            q += " AND txn_date LIKE ?"
            a.append(month + "%")
        if category:
            q += " AND category=?"
            a.append(category)
        q += " ORDER BY txn_date DESC, id DESC LIMIT ? OFFSET ?"
        with self.tx() as t:
            return t.all(q, tuple(a + [limit, offset]))

    def list_plans(self, user_id, status=None, limit=100):
        q, a = "SELECT id,type,inputs_json,result_json,status,created_at FROM plans WHERE user_id=?", [user_id]
        if status:
            q += " AND status=?"
            a.append(status)
        q += " ORDER BY id DESC LIMIT ?"
        with self.tx() as t:
            rows = t.all(q, tuple(a + [limit]))
        for r in rows:
            r["inputs"], r["result"] = _j(r.pop("inputs_json"), {}), _j(r.pop("result_json"), {})
        return rows

    def list_audit(self, user_id, limit=100):
        with self.tx() as t:
            rows = t.all("SELECT id,agent,action,detail,created_at FROM audit_log WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))
        for r in rows:
            r["detail"] = _j(r["detail"], r["detail"])
        return rows

    def list_monthly_plans(self, user_id):
        with self.tx() as t:
            rows = t.all("SELECT id,month,version,status,plan_json,source,created_at FROM monthly_plans WHERE user_id=? ORDER BY month DESC, version DESC", (user_id,))
        for r in rows:
            r["plan"] = _j(r.pop("plan_json"), {})
        return rows


class Repo(_Extras):
    def __init__(self, dsn: str = ":memory:", pool_size: int = 10, transport: str = "auto"):
        self.pg = dsn.startswith(("postgres://", "postgresql://"))
        self.dsn = dsn
        self.http = False
        if self.pg and transport != "tcp":
            from .neon import NeonHttp, reachable_tcp
            self.http = transport == "https" or not reachable_tcp(dsn)
        if self.http:
            self.has_vector = False
            self._http = NeonHttp(dsn)
            cur = HttpCursor(self._http)
            for stmt in filter(None, (s.strip() for s in schema_sql(True).split(";"))):
                cur.execute(stmt)
            for stmt in PG_EXTRA:
                cur.execute(stmt)
            cur.flush()
        elif self.pg:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
            self.pool = ConnectionPool(dsn, min_size=1, max_size=pool_size, kwargs={"row_factory": dict_row}, open=True,
                                       check=ConnectionPool.check_connection, max_idle=240, timeout=float(os.getenv("DISHA_DB_TIMEOUT", "12")))
            weakref.finalize(self, self.pool.close)
            with self.pool.connection() as c:
                c.execute("SELECT pg_advisory_xact_lock(727201)")
                for stmt in filter(None, (s.strip() for s in schema_sql(True).split(";"))):
                    c.execute(stmt)
                for stmt in PG_EXTRA:
                    c.execute(stmt)
            self.has_vector = self._enable_vector()
        else:
            self.has_vector = False
            self._lock = threading.RLock()
            self._conn = sqlite3.connect(dsn, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.executescript(schema_sql(False))

    def _enable_vector(self) -> bool:
        try:
            with self.pool.connection() as c:
                for stmt in PG_VECTOR:
                    c.execute(stmt)
            return True
        except Exception:
            return False

    @contextmanager
    def tx(self):
        """`with repo.tx() as t:` -> commits on success, rolls back on error."""
        if self.http:
            cur = HttpCursor(self._http)
            try:
                yield _Tx(cur, True)
                cur.flush()
            except Exception:
                cur.discard()
                raise
        elif self.pg:
            with self.pool.connection() as conn:          # commits on clean exit, rolls back on exception
                with conn.cursor() as cur:
                    yield _Tx(cur, True)
        else:
            with self._lock:
                cur = self._conn.cursor()
                try:
                    yield _Tx(cur, False)
                    self._conn.commit()
                except Exception:
                    self._conn.rollback()
                    raise

    def close(self) -> None:
        if self.pg and not self.http and not self.pool.closed:
            self.pool.close()

    def count(self, table: str, user_id: str) -> int:
        assert table in USER_TABLES
        with self.tx() as t:
            return list(t.one(f"SELECT COUNT(*) AS n FROM {table} WHERE user_id=?", (user_id,)).values())[0]

    def list_user_ids(self) -> list[str]:
        with self.tx() as t:
            return [r["user_id"] for r in t.all("SELECT user_id FROM profiles ORDER BY user_id")]

    # ---- consent -------------------------------------------------------------------
    def record_consent(self, user_id: str, scope: str = "statements+form", version: str = "v1") -> None:
        with self.tx() as t:
            t.run("INSERT INTO consents(user_id, scope, version, granted_at) VALUES (?,?,?,?)",
                  (user_id, scope, version, _now()))

    def has_consent(self, user_id: str) -> bool:
        with self.tx() as t:
            return t.one("SELECT 1 AS x FROM consents WHERE user_id=? AND revoked_at IS NULL LIMIT 1", (user_id,)) is not None

    # ---- profile -------------------------------------------------------------------
    def save_profile(self, user_id: str, form: dict, expense_rows: list[dict]) -> None:
        with self.tx() as t:
            t.run("INSERT INTO profiles(user_id, form_json, updated_at) VALUES (?,?,?) "
                  "ON CONFLICT(user_id) DO UPDATE SET form_json=excluded.form_json, updated_at=excluded.updated_at",
                  (user_id, _dump(form), _now()))
            t.run("DELETE FROM expense_items WHERE user_id=?", (user_id,))
            t.many("INSERT INTO expense_items(user_id,label,amount_monthly,type,type_source,category) VALUES (?,?,?,?,?,?)",
                   [(user_id, r["label"], r["amount_monthly"], r["type"], r["type_source"], r["category"]) for r in expense_rows])

    def save_persona(self, user_id: str, persona: str, reasons: list[str]) -> None:
        with self.tx() as t:
            t.run("UPDATE profiles SET persona=?, persona_reasons=?, updated_at=? WHERE user_id=?",
                  (persona, _dump(reasons), _now(), user_id))

    def save_derived(self, user_id: str, profile: dict, signals: dict) -> None:
        with self.tx() as t:
            t.run("UPDATE profiles SET profile_json=?, signals_json=?, updated_at=? WHERE user_id=?",
                  (_dump(profile), _dump(signals), _now(), user_id))

    def get_profile(self, user_id: str) -> dict | None:
        """JSON columns are returned as JSON text on both databases (callers json.loads them)."""
        with self.tx() as t:
            row = t.one("SELECT * FROM profiles WHERE user_id=?", (user_id,))
        if row:
            for c in JSON_COLS:
                if row.get(c) is not None and not isinstance(row[c], str):
                    row[c] = _dump(row[c])
        return row

    # ---- statements and transactions -----------------------------------------------
    def statement_exists(self, user_id: str, file_hash: str) -> bool:
        with self.tx() as t:
            return t.one("SELECT 1 AS x FROM statements WHERE user_id=? AND file_hash=?", (user_id, file_hash)) is not None

    def add_statement(self, user_id: str, source_name: str, file_hash: str, df: pd.DataFrame) -> tuple[int, int]:
        """Insert a parsed statement in ONE transaction. Returns (rows_total, rows_new). Duplicate rows are skipped."""
        with self.tx() as t:
            sid = t.insert(
                "INSERT INTO statements(user_id, source_name, file_hash, period_start, period_end, rows_total, uploaded_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (user_id, source_name, file_hash, df["date"].min().date().isoformat(),
                 df["date"].max().date().isoformat(), len(df), _now()))
            before = t.one("SELECT COUNT(*) AS n FROM transactions WHERE user_id=?", (user_id,))["n"]
            for r in df.itertuples(index=False):
                t.run("INSERT INTO transactions(user_id,statement_id,txn_hash,txn_date,narration,debit,credit,balance,"
                      "category,category_source) VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                      (user_id, sid, r.txn_hash, r.date.date().isoformat(), r.narration, float(r.debit), float(r.credit),
                       None if pd.isna(r.balance) else float(r.balance), r.category, r.category_source))
            new = t.one("SELECT COUNT(*) AS n FROM transactions WHERE user_id=?", (user_id,))["n"] - before
            t.run("UPDATE statements SET rows_new=? WHERE id=?", (new, sid))
        return len(df), new

    def get_transactions(self, user_id: str) -> pd.DataFrame:
        with self.tx() as t:
            rows = t.all("SELECT * FROM transactions WHERE user_id=? ORDER BY txn_date, id", (user_id,))
        df = pd.DataFrame(rows, columns=["id", "user_id", "statement_id", "txn_hash", "txn_date", "narration", "debit",
                                         "credit", "balance", "category", "category_source"])
        if not df.empty:
            df["txn_date"] = pd.to_datetime(df["txn_date"])
            for c in ("debit", "credit", "balance"):
                df[c] = df[c].astype(float)
        return df

    # ---- reads used by the Wellness agent ------------------------------------------
    def get_form(self, user_id: str) -> dict | None:
        p = self.get_profile(user_id)
        return json.loads(p["form_json"]) if p else None

    def update_form_json(self, user_id: str, form: dict) -> None:
        with self.tx() as t:
            t.run("UPDATE profiles SET form_json=?, updated_at=? WHERE user_id=?", (_dump(form), _now(), user_id))

    def get_derived(self, user_id: str) -> tuple[dict, dict]:
        p = self.get_profile(user_id) or {}
        return json.loads(p.get("profile_json") or "{}"), json.loads(p.get("signals_json") or "{}")

    def get_expense_items(self, user_id: str) -> list[dict]:
        with self.tx() as t:
            return t.all("SELECT label, amount_monthly, type, category FROM expense_items WHERE user_id=?", (user_id,))

    def latest_balance(self, user_id: str) -> float | None:
        with self.tx() as t:
            r = t.one("SELECT balance FROM transactions WHERE user_id=? ORDER BY txn_date DESC, id DESC LIMIT 1", (user_id,))
        return float(r["balance"]) if r and r["balance"] is not None else None

    def update_salary(self, user_id: str, new_salary: float, effective_from: str, source: str = "user") -> None:
        form = self.get_form(user_id)
        form["monthly_salary"] = new_salary
        prof, sig = self.get_derived(user_id)
        with self.tx() as t:
            t.run("UPDATE profiles SET form_json=?, updated_at=? WHERE user_id=?", (_dump(form), _now(), user_id))
            if prof:
                prof["income"] = new_salary
                t.run("UPDATE profiles SET profile_json=?, signals_json=?, updated_at=? WHERE user_id=?",
                      (_dump(prof), _dump(sig), _now(), user_id))
            t.run("INSERT INTO salary_history(user_id, amount, effective_from, source) VALUES (?,?,?,?)",
                  (user_id, new_salary, effective_from, source))

    def salary_history(self, user_id: str) -> list[dict]:
        with self.tx() as t:
            return t.all("SELECT amount, effective_from, source FROM salary_history WHERE user_id=? ORDER BY effective_from, id", (user_id,))

    # ---- events (written by the Wellness agent, the Life Event agent and the user) -----
    def add_event(self, user_id: str, type_: str, event_date: str, amount: float, category: str = "", note: str = "",
                  status: str = "confirmed", source: str = "user", detail: dict | None = None,
                  dedupe_key: str | None = None) -> int:
        """Returns the event id. With a dedupe_key, the same event is never stored twice (returns the existing id)."""
        with self.tx() as t:
            if dedupe_key:
                ex = t.one("SELECT id FROM events WHERE user_id=? AND dedupe_key=?", (user_id, dedupe_key))
                if ex:
                    return ex["id"]
            return t.insert(
                "INSERT INTO events(user_id,type,event_date,amount,category,note,status,created_at,source,detail_json,dedupe_key)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (user_id, type_, event_date, amount, category, note, status, _now(), source, _dump(detail or {}), dedupe_key))

    def _event(self, r: dict | None) -> dict | None:
        if r:
            r["detail"] = _j(r.pop("detail_json", None), {})
        return r

    def get_events(self, user_id: str, month: str | None = None, status: str | None = "confirmed") -> list[dict]:
        q, args = "SELECT * FROM events WHERE user_id=?", [user_id]
        if status:
            q, args = q + " AND status=?", args + [status]
        if month:
            q, args = q + " AND substr(event_date,1,7)=?", args + [month]
        with self.tx() as t:
            return [self._event(r) for r in t.all(q + " ORDER BY event_date, id", args)]

    def get_event(self, event_id: int) -> dict | None:
        with self.tx() as t:
            return self._event(t.one("SELECT * FROM events WHERE id=?", (event_id,)))

    def set_event_status(self, event_id: int, status: str) -> None:
        with self.tx() as t:
            t.run("UPDATE events SET status=? WHERE id=?", (status, event_id))

    # ---- monthly plans and reviews -------------------------------------------------
    def add_monthly_plan(self, user_id: str, month: str, plan: dict, source: str = "auto") -> int:
        """Saves a new version for the month and supersedes older ones. Returns the plan id."""
        with self.tx() as t:
            v = t.one("SELECT COALESCE(MAX(version),0) AS v FROM monthly_plans WHERE user_id=? AND month=?", (user_id, month))["v"] + 1
            t.run("UPDATE monthly_plans SET status='superseded' WHERE user_id=? AND month=? AND status='active'", (user_id, month))
            plan = {**plan, "month": month, "version": v}
            return t.insert("INSERT INTO monthly_plans(user_id,month,version,status,plan_json,source,created_at) VALUES (?,?,?,?,?,?,?)",
                            (user_id, month, v, "active", _dump(plan), source, _now()))

    def get_monthly_plans(self, user_id: str, month: str) -> list[dict]:
        with self.tx() as t:
            rows = t.all("SELECT * FROM monthly_plans WHERE user_id=? AND month=? ORDER BY version", (user_id, month))
        return [{**r, "plan": _j(r["plan_json"], {})} for r in rows]

    def get_active_monthly_plan(self, user_id: str, month: str) -> dict | None:
        rows = [p for p in self.get_monthly_plans(user_id, month) if p["status"] == "active"]
        return rows[-1] if rows else None

    def save_review(self, user_id: str, month: str, monthly_plan_id: int, score: float, status: str,
                    details: dict, message: str, options: dict | None, streak: int) -> int:
        with self.tx() as t:
            t.run("DELETE FROM plan_reviews WHERE user_id=? AND month=?", (user_id, month))
            return t.insert(
                "INSERT INTO plan_reviews(user_id,month,monthly_plan_id,score,status,details_json,message,options_json,"
                "streak,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (user_id, month, monthly_plan_id, score, status, _dump(details), message,
                 _dump(options) if options else None, streak, _now()))

    def _review_row(self, r: dict | None) -> dict | None:
        if not r:
            return None
        r["details"] = _j(r.pop("details_json"), {})
        r["options"] = _j(r.pop("options_json"), None)
        return r

    def get_review(self, user_id: str, month: str) -> dict | None:
        with self.tx() as t:
            return self._review_row(t.one("SELECT * FROM plan_reviews WHERE user_id=? AND month=?", (user_id, month)))

    def get_review_by_id(self, review_id: int) -> dict | None:
        with self.tx() as t:
            return self._review_row(t.one("SELECT * FROM plan_reviews WHERE id=?", (review_id,)))

    def list_reviews(self, user_id: str) -> list[dict]:
        with self.tx() as t:
            return [self._review_row(r) for r in t.all("SELECT * FROM plan_reviews WHERE user_id=? ORDER BY month", (user_id,))]

    def set_review_option(self, review_id: int, option: str) -> None:
        with self.tx() as t:
            t.run("UPDATE plan_reviews SET accepted_option=? WHERE id=?", (option, review_id))

    # ---- generic plans (hike, recovery, invest, purchase, blueprint) ---------------
    def add_plan(self, user_id: str, type_: str, inputs: dict, result: dict, status: str = "proposed") -> int:
        with self.tx() as t:
            return t.insert("INSERT INTO plans(user_id,type,inputs_json,result_json,status,created_at) VALUES (?,?,?,?,?,?)",
                            (user_id, type_, _dump(inputs), _dump(result), status, _now()))

    def get_plan(self, plan_id: int) -> dict | None:
        with self.tx() as t:
            r = t.one("SELECT * FROM plans WHERE id=?", (plan_id,))
        if not r:
            return None
        r["inputs"], r["result"] = _j(r.pop("inputs_json"), {}), _j(r.pop("result_json"), {})
        return r

    def get_latest_plan(self, user_id: str, type_: str, status: str = "active") -> dict | None:
        with self.tx() as t:
            r = t.one("SELECT id FROM plans WHERE user_id=? AND type=? AND status=? ORDER BY id DESC LIMIT 1", (user_id, type_, status))
        return self.get_plan(r["id"]) if r else None

    def update_plan(self, plan_id: int, result: dict | None = None, status: str | None = None) -> None:
        with self.tx() as t:
            if result is not None:
                t.run("UPDATE plans SET result_json=? WHERE id=?", (_dump(result), plan_id))
            if status is not None:
                t.run("UPDATE plans SET status=? WHERE id=?", (status, plan_id))

    # ---- Fraud & Trust agent: registry, checks, alerts -----------------------------
    def upsert_registry(self, entries: list[dict]) -> int:
        with self.tx() as t:
            for e in entries:
                t.run("INSERT INTO registry_entries(name,kind,regulator,reg_no,domains,url,source_url,note,verified_on)"
                      " VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(name,kind) DO UPDATE SET regulator=excluded.regulator,"
                      " reg_no=excluded.reg_no, domains=excluded.domains, url=excluded.url, source_url=excluded.source_url,"
                      " note=excluded.note, verified_on=excluded.verified_on",
                      (e["name"], e["kind"], e.get("regulator"), e.get("reg_no"), ",".join(e.get("domains", [])),
                       e.get("url"), e.get("source_url"), e.get("note"), e.get("verified_on")))
        return len(entries)

    def registry(self, kind: str | None = None) -> list[dict]:
        with self.tx() as t:
            rows = (t.all("SELECT * FROM registry_entries WHERE active=1 AND kind=? ORDER BY name", (kind,)) if kind
                    else t.all("SELECT * FROM registry_entries WHERE active=1 ORDER BY name"))
        for r in rows:
            r["domains"] = [d for d in (r["domains"] or "").split(",") if d]
        return rows

    def add_trust_check(self, user_id: str, query: dict, verdict: str, risk: float, result: dict) -> int:
        with self.tx() as t:
            return t.insert("INSERT INTO trust_checks(user_id,query_json,verdict,risk_score,result_json,created_at) VALUES (?,?,?,?,?,?)",
                            (user_id, _dump(query), verdict, risk, _dump(result), _now()))

    def list_trust_checks(self, user_id: str, limit: int = 20) -> list[dict]:
        with self.tx() as t:
            rows = t.all("SELECT * FROM trust_checks WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit))
        return [{**r, "query": _j(r.pop("query_json"), {}), "result": _j(r.pop("result_json"), {})} for r in rows]

    def add_fraud_alert(self, user_id: str, txn_hash: str, kind: str, severity: str, detail: dict) -> int | None:
        """None when this alert already exists (so re-scanning never duplicates)."""
        with self.tx() as t:
            if t.one("SELECT 1 AS x FROM fraud_alerts WHERE user_id=? AND txn_hash=? AND kind=?", (user_id, txn_hash, kind)):
                return None
            return t.insert("INSERT INTO fraud_alerts(user_id,txn_hash,kind,severity,detail_json,created_at) VALUES (?,?,?,?,?,?)",
                            (user_id, txn_hash, kind, severity, _dump(detail), _now()))

    def list_fraud_alerts(self, user_id: str, status: str | None = "open") -> list[dict]:
        with self.tx() as t:
            rows = (t.all("SELECT * FROM fraud_alerts WHERE user_id=? AND status=? ORDER BY id", (user_id, status)) if status
                    else t.all("SELECT * FROM fraud_alerts WHERE user_id=? ORDER BY id", (user_id,)))
        return [{**r, "detail": _j(r.pop("detail_json"), {})} for r in rows]

    def get_fraud_alert(self, alert_id: int) -> dict | None:
        with self.tx() as t:
            r = t.one("SELECT * FROM fraud_alerts WHERE id=?", (alert_id,))
        return {**r, "detail": _j(r.pop("detail_json"), {})} if r else None

    def set_alert_status(self, alert_id: int, status: str) -> None:
        with self.tx() as t:
            t.run("UPDATE fraud_alerts SET status=? WHERE id=?", (status, alert_id))

    # ---- Engagement agent: notifications and goals ---------------------------------
    def add_notification(self, user_id: str, kind: str, title: str, body: str, payload: dict | None = None,
                         dedupe_key: str | None = None) -> int | None:
        """None if a notification with the same dedupe_key already exists (so cron reruns never spam)."""
        with self.tx() as t:
            if dedupe_key and t.one("SELECT 1 AS x FROM notifications WHERE user_id=? AND dedupe_key=?", (user_id, dedupe_key)):
                return None
            return t.insert("INSERT INTO notifications(user_id,kind,title,body,payload_json,dedupe_key,created_at) VALUES (?,?,?,?,?,?,?)",
                            (user_id, kind, title, body, _dump(payload or {}), dedupe_key, _now()))

    def list_notifications(self, user_id: str, status: str | None = None, limit: int = 50) -> list[dict]:
        with self.tx() as t:
            rows = (t.all("SELECT * FROM notifications WHERE user_id=? AND status=? ORDER BY id DESC LIMIT ?", (user_id, status, limit))
                    if status else t.all("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT ?", (user_id, limit)))
        return [{**r, "payload": _j(r.pop("payload_json"), {})} for r in rows]

    def mark_notification(self, notification_id: int, status: str) -> None:
        with self.tx() as t:
            t.run("UPDATE notifications SET status=? WHERE id=?", (status, notification_id))

    def add_goal(self, user_id: str, name: str, target_amount: float, target_date: str | None) -> int:
        with self.tx() as t:
            return t.insert("INSERT INTO goals(user_id,name,target_amount,target_date,created_at) VALUES (?,?,?,?,?)",
                            (user_id, name, target_amount, target_date, _now()))

    def list_goals(self, user_id: str, status: str | None = "active") -> list[dict]:
        with self.tx() as t:
            return (t.all("SELECT * FROM goals WHERE user_id=? AND status=? ORDER BY id", (user_id, status)) if status
                    else t.all("SELECT * FROM goals WHERE user_id=? ORDER BY id", (user_id,)))

    def update_goal(self, goal_id: int, saved_amount: float | None = None, status: str | None = None) -> None:
        with self.tx() as t:
            if saved_amount is not None:
                t.run("UPDATE goals SET saved_amount=? WHERE id=?", (saved_amount, goal_id))
            if status is not None:
                t.run("UPDATE goals SET status=? WHERE id=?", (status, goal_id))

    # ---- adjustments the user approved (an extra monthly cost, an income change...), read by every later calculation
    def get_prefs(self, user_id: str) -> dict:
        with self.tx() as t:
            r = t.one("SELECT prefs_json FROM user_settings WHERE user_id=?", (user_id,))
        return _j(r["prefs_json"], {}) if r else {}

    def put_prefs(self, user_id: str, prefs: dict) -> None:
        with self.tx() as t:
            t.run("INSERT INTO user_settings(user_id,prefs_json,updated_at) VALUES (?,?,?) "
                  "ON CONFLICT(user_id) DO UPDATE SET prefs_json=excluded.prefs_json, updated_at=excluded.updated_at",
                  (user_id, _dump(prefs), _now()))

    def get_adjustments(self, user_id: str) -> list[dict]:
        return [a for a in self.get_prefs(user_id).get("adjustments", []) if not a.get("stopped")]

    def add_adjustment(self, user_id: str, adj: dict) -> None:
        prefs = self.get_prefs(user_id)
        prefs.setdefault("adjustments", []).append({**adj, "created_at": _now()})
        self.put_prefs(user_id, prefs)

    def end_adjustments(self, user_id: str, plan_id: int, remove: bool) -> None:
        prefs = self.get_prefs(user_id)
        keep = []
        for a in prefs.get("adjustments", []):
            if a.get("plan_id") == plan_id:
                if remove:
                    continue
                a = {**a, "stopped": True}
            keep.append(a)
        prefs["adjustments"] = keep
        self.put_prefs(user_id, prefs)

    def retire_monthly_plan(self, plan_id: int) -> None:
        """Cancels this version and brings back the one it replaced, so the month reads as it did before."""
        with self.tx() as t:
            r = t.one("SELECT user_id,month FROM monthly_plans WHERE id=?", (plan_id,))
            if not r:
                return
            t.run("UPDATE monthly_plans SET status='cancelled' WHERE id=?", (plan_id,))
            if not t.one("SELECT 1 AS x FROM monthly_plans WHERE user_id=? AND month=? AND status='active'", (r["user_id"], r["month"])):
                prev = t.one("SELECT id FROM monthly_plans WHERE user_id=? AND month=? AND status='superseded' ORDER BY version DESC LIMIT 1",
                             (r["user_id"], r["month"]))
                if prev:
                    t.run("UPDATE monthly_plans SET status='active' WHERE id=?", (prev["id"],))

    def counts_for_menu(self, user_id: str) -> dict:
        with self.tx() as t:
            q = lambda sql: (t.one(sql, (user_id,)) or {"n": 0})["n"]
            return {"approvals": q("SELECT COUNT(*) AS n FROM plans WHERE user_id=?") + len(self.get_prefs(user_id).get("edits", [])),
                    "audit": q("SELECT COUNT(*) AS n FROM audit_log WHERE user_id=?"),
                    "alerts": q("SELECT COUNT(*) AS n FROM fraud_alerts WHERE user_id=? AND status='open'")}

    # ---- settings and job locks --------------------------------------------------------------
    def get_settings(self, user_id: str) -> dict:
        with self.tx() as t:
            r = t.one("SELECT prefs_json FROM user_settings WHERE user_id=?", (user_id,))
        return {"max_per_week": 4, "nudges": True, **(_j(r["prefs_json"], {}) if r else {})}

    def set_settings(self, user_id: str, prefs: dict) -> dict:
        allowed = {"max_per_week": int, "nudges": bool}
        cur = self.get_settings(user_id)
        cur.update({k: allowed[k](v) for k, v in prefs.items() if k in allowed})
        cur["max_per_week"] = max(0, min(14, cur["max_per_week"]))
        self.put_prefs(user_id, cur)
        return cur

    @contextmanager
    def advisory_lock(self, name: str):
        """Only one app instance runs a job at a time (PostgreSQL advisory lock; replaces a Redis lock).
        Yields True if this instance got the lock. SQLite: always True."""
        if not self.pg or self.http:
            yield True
            return
        import zlib
        key = zlib.crc32(name.encode())
        with self.pool.connection() as c:
            got = c.execute("SELECT pg_try_advisory_lock(%s) AS got", (key,)).fetchone()["got"]
            try:
                yield got
            finally:
                if got:
                    c.execute("SELECT pg_advisory_unlock(%s)", (key,))

    # ---- audit and delete ----------------------------------------------------------
    def audit(self, user_id: str, agent: str, action: str, detail: dict | str = "") -> None:
        with self.tx() as t:
            t.run("INSERT INTO audit_log(user_id,agent,action,detail,created_at) VALUES (?,?,?,?,?)",
                  (user_id, agent, action, _dump(detail), _now()))

    # ---- user category corrections (stored once, reused on every later statement) -------
    def list_category_rules(self, user_id: str) -> list[tuple[str, str]]:
        with self.tx() as t:
            return [(r["keyword"], r["category"]) for r in t.all("SELECT keyword, category FROM category_rules WHERE user_id=? ORDER BY id DESC", (user_id,))]

    def correct_category(self, user_id: str, tx_id: int, category: str, keyword: str | None) -> dict | None:
        """Set one transaction's category. With a keyword, also remember the rule and re-label every matching row."""
        with self.tx() as t:
            row = t.one("SELECT id, narration FROM transactions WHERE user_id=? AND id=?", (user_id, tx_id))
            if not row:
                return None
            t.run("UPDATE transactions SET category=?, category_source='user' WHERE user_id=? AND id=?", (category, user_id, tx_id))
            n = 1
            if keyword:
                kw = keyword.lower()
                if not t.one("SELECT 1 AS x FROM category_rules WHERE user_id=? AND keyword=?", (user_id, kw)):
                    t.run("INSERT INTO category_rules(user_id,keyword,category,created_at) VALUES (?,?,?,?)", (user_id, kw, category, _now()))
                else:
                    t.run("UPDATE category_rules SET category=? WHERE user_id=? AND keyword=?", (category, user_id, kw))
                rows = t.all("SELECT id, narration FROM transactions WHERE user_id=? AND id<>?", (user_id, tx_id))
                from . import config as _cfg
                ids = [r["id"] for r in rows if _cfg.has_kw(f" {str(r['narration']).lower()} ", kw)]
                for i in ids:
                    t.run("UPDATE transactions SET category=?, category_source='user' WHERE user_id=? AND id=?", (category, user_id, i))
                n += len(ids)
        return {"updated": n, "keyword": keyword, "category": category}

    def delete_user(self, user_id: str) -> None:
        with self.tx() as t:
            for tb in USER_TABLES:
                t.run(f"DELETE FROM {tb} WHERE user_id=?", (user_id,))
            t.run("DELETE FROM users WHERE id=?", (user_id,))
            if self.pg and not self.http:
                for tb in ("checkpoint_writes", "checkpoint_blobs", "checkpoints"):
                    t.run("SAVEPOINT cp")
                    try:
                        t.run(f"DELETE FROM {tb} WHERE thread_id LIKE ?", (user_id + "-%",))
                        t.run("RELEASE SAVEPOINT cp")
                    except Exception:
                        t.run("ROLLBACK TO SAVEPOINT cp")
            t.run("INSERT INTO audit_log(user_id,agent,action,detail,created_at) VALUES (?,?,?,?,?)",
                  (user_id, "privacy", "delete_my_data", _dump(""), _now()))


def make_checkpointer(dsn: str, http: bool = False):
    """LangGraph checkpointer. PostgreSQL DSN -> PostgresSaver (own pool, tables created once); otherwise SQLite/in-memory."""
    if dsn.startswith(("postgres://", "postgresql://")) and not http:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        pool = ConnectionPool(dsn, min_size=1, max_size=5, open=True,
                              kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        saver = PostgresSaver(pool)
        weakref.finalize(saver, pool.close)
        saver.setup()
        return saver
    from langgraph.checkpoint.memory import InMemorySaver
    return InMemorySaver()


def default_dsn() -> str:
    """Neon when DATABASE_URL or NEON_API_KEY is set (never a silent local fallback, so data cannot split in two places);
    otherwise one SQLite file at a fixed path that does not depend on the folder the app was started from."""
    from pathlib import Path
    from .neon import resolve_database_url
    url = resolve_database_url()
    if url:
        return url
    path = Path(os.getenv("DISHA_DB") or Path(__file__).resolve().parent.parent / "data" / "disha.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)
