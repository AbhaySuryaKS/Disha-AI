"""Daily background job. No Redis, no Celery: run it from cron, systemd timer, Render/Railway cron, or APScheduler.

    python -m disha.jobs            # runs the pipeline for every user, once
    0 7 * * *  cd /app && python -m disha.jobs

Safe to run on several servers or twice by mistake: a PostgreSQL advisory lock lets one instance work at a time,
and every notification/alert has a dedupe key.
"""
from __future__ import annotations


import sys
from datetime import date

from .db import Repo, default_dsn
from .pipeline import build_pipeline_graph


def run_daily(repo: Repo, today: date | None = None, deliver=None) -> dict:
    today = today or date.today()
    with repo.advisory_lock("disha_daily_job") as got:
        if not got:
            return {"skipped": "another instance is already running the daily job"}
        pipe, out = build_pipeline_graph(repo, deliver), {"users": 0, "errors": {}}
        for uid in repo.list_user_ids():
            res = pipe.invoke({"user_id": uid, "today": today.isoformat()})["result"]
            out["users"] += 1
            if res["errors"]:
                out["errors"][uid] = res["errors"]
        return out


if __name__ == "__main__":
    dsn = default_dsn()
    print(run_daily(Repo(dsn)))
    sys.exit(0)
