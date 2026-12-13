"""Agent 5: Engagement, built with LangGraph.

    load -> generate -> cap_and_dedupe -> persist -> finalize

Delivery is in-app (GET /notifications). Push, email or WhatsApp senders can be added in `deliver()`
without touching the rules. No Redis: scheduling is a cron job (app/jobs.py) and the queue is the notifications table.
"""
from __future__ import annotations

from datetime import date
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from ..db import Repo
from ..wellness.writer import RENDERERS
from .nudges import apply_caps, generate

AGENT = "engagement"


class EngageState(TypedDict, total=False):
    user_id: str
    today: str
    candidates: list
    chosen: list
    created: list
    result: dict


def build_engagement_graph(repo: Repo, deliver: Callable[[str, dict], None] | None = None):
    def gen(state: EngageState):
        today = date.fromisoformat(state["today"]) if state.get("today") else date.today()
        return {"candidates": generate(repo, state["user_id"], today), "today": today.isoformat()}

    def cap(state: EngageState):
        return {"chosen": apply_caps(repo, state["user_id"], state["candidates"], date.fromisoformat(state["today"]))}

    def persist(state: EngageState):
        created = []
        for n in state["chosen"]:
            nid = repo.add_notification(state["user_id"], n["kind"], n["title"], n["body"],
                                        {**n["payload"], "priority": n["priority"]}, n["dedupe_key"])
            if nid:
                created.append({**n, "id": nid})
                if deliver:                                     # plug push / email here
                    try:
                        deliver(state["user_id"], n)
                    except Exception:
                        repo.audit(state["user_id"], AGENT, "deliver_failed", {"id": nid})
        return {"created": created}

    def finalize(state: EngageState):
        unread = repo.list_notifications(state["user_id"], "unread")
        return {"result": {"type": "engagement", "created": len(state["created"]), "unread": len(unread),
                           "titles": [c["title"] for c in state["created"]]}}

    g = StateGraph(EngageState)
    for n, f in [("generate", gen), ("cap_and_dedupe", cap), ("persist", persist), ("finalize", finalize)]:
        g.add_node(n, f)
    g.add_edge(START, "generate"); g.add_edge("generate", "cap_and_dedupe"); g.add_edge("cap_and_dedupe", "persist")
    g.add_edge("persist", "finalize"); g.add_edge("finalize", END)
    return g.compile()


RENDERERS["engagement"] = lambda p: (f"You have {p['unread']} unread update(s)." if p["unread"] else "You are all caught up.")
