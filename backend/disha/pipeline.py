"""The orchestrator: what runs after every statement upload, as one LangGraph.

    fraud_scan -> life_detect -> wellness_monthly -> engagement -> finalize

Each step is the compiled graph of one agent. A failure in one step is recorded and the next step still runs,
so a problem in (say) fraud scanning never blocks the monthly plan.
"""
from __future__ import annotations

from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .db import Repo
from .engage.graph import build_engagement_graph
from .life.graph import build_life_detect_graph
from .trust.graph import build_fraud_scan_graph
from .wellness.graph import build_wellness_batch_graph


class PipelineState(TypedDict, total=False):
    user_id: str
    month: str
    today: str
    steps: dict
    errors: dict
    result: dict


def build_pipeline_graph(repo: Repo, deliver=None):
    scan, life = build_fraud_scan_graph(repo), build_life_detect_graph(repo)
    well, eng = build_wellness_batch_graph(repo), build_engagement_graph(repo, deliver)

    def step(name, graph, build_input):
        def run(state: PipelineState):
            steps, errors = dict(state.get("steps") or {}), dict(state.get("errors") or {})
            try:
                steps[name] = graph.invoke(build_input(state)).get("result")
            except Exception as e:                              # isolate failures
                errors[name] = f"{type(e).__name__}: {e}"
                repo.audit(state["user_id"], "pipeline", f"{name}_failed", errors[name])
            return {"steps": steps, "errors": errors}
        return run

    def finalize(state: PipelineState):
        return {"result": {"type": "pipeline", "steps": state.get("steps", {}), "errors": state.get("errors", {})}}

    g = StateGraph(PipelineState)
    g.add_node("fraud_scan", step("fraud_scan", scan, lambda s: {"user_id": s["user_id"]}))
    g.add_node("life_detect", step("life_detect", life, lambda s: {"user_id": s["user_id"]}))
    g.add_node("wellness_monthly", step("wellness_monthly", well, lambda s: {"user_id": s["user_id"], **({"month": s["month"]} if s.get("month") else {})}))
    g.add_node("engagement", step("engagement", eng, lambda s: {"user_id": s["user_id"], **({"today": s["today"]} if s.get("today") else {})}))
    g.add_node("finalize", finalize)
    g.add_edge(START, "fraud_scan"); g.add_edge("fraud_scan", "life_detect"); g.add_edge("life_detect", "wellness_monthly")
    g.add_edge("wellness_monthly", "engagement"); g.add_edge("engagement", "finalize"); g.add_edge("finalize", END)
    return g.compile()
