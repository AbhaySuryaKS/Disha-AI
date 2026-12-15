"""FastAPI layer for all five DISHA agents.

Standalone:   uvicorn disha.api:app --port 8000
Inside YOUR backend:
    from disha.api import create_router
    app.include_router(create_router(), prefix="/disha")           # or create_router(repo=my_repo)
Env:  DATABASE_URL=postgresql://user:pass@localhost:5432/disha   (app data AND paused graph runs; no Redis)
      (unset -> one SQLite file under backend/data, for quick local runs only)
      DISHA_ORIGINS=http://localhost:3000   (allowed frontend origins, comma separated)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from langgraph.types import Command

from .auth import build_auth_router, limit, make_guard
from .db import Repo, default_dsn, make_checkpointer
from .integrations.mailer import make_deliver
from .knowledge import embed_missing, make_embedder, make_retriever, seed_knowledge
from .graph import build_acquisition_graph
from .jobs import run_daily
from .life.graph import build_life_respond_graph
from .pipeline import build_pipeline_graph
from .trust.graph import build_fraud_scan_graph, build_trust_graph, resolve_alert
from .commitments import loan_math, tracker
from .edits import add_edit, apply_due, cancel_edit
from .wellness.actions import apply_plan, apply_review_option, cancel_plan
from .wellness.writer import render as render_text
from .wellness.context import compute_metrics, health_score, load_context
from .advisor import Advisor, AdvisorUnavailable
from . import openai_client
from .narrator import narrate
from .agents import LifeAgent, TrustAgent
from .engage.adoption import timeline as adoption_timeline
from .ingestion import rule_keyword
from . import config as cfg
from .wellness.graph import build_wellness_batch_graph, plan_month_for

class RunRequest(BaseModel):
    user_id: str
    month: Optional[str] = None            # e.g. "2026-09"; default = latest month with data


class CategoryFix(BaseModel):
    user_id: str
    category: str
    remember: bool = True


class SalaryChange(BaseModel):
    user_id: str
    amount: float
    effective_from: Optional[str] = None


class ChatRequest(BaseModel):
    user_id: str
    message: str


AskRequest = ChatRequest


class CancelRequest(BaseModel):
    mode: str


class EditRequest(BaseModel):
    user_id: str
    section: str
    index: Optional[int] = None
    changes: dict
    effective_from: str


class AcceptRequest(BaseModel):
    option: Optional[str] = None


class PipelineRequest(BaseModel):
    user_id: str
    month: Optional[str] = None


class TrustRequest(BaseModel):
    user_id: str
    description: str
    url: Optional[str] = None
    reg_no: Optional[str] = None
    name: Optional[str] = None
    promised_return: Optional[float] = None
    period: Optional[str] = None            # day | week | month | year


class ResolveAlertRequest(BaseModel):
    user_id: str
    was_me: bool


class DeclareRequest(BaseModel):
    user_id: str
    message: str


class EventActionRequest(BaseModel):
    user_id: str
    answers: dict = {}


class SettingsRequest(BaseModel):
    max_per_week: Optional[int] = None
    nudges: Optional[bool] = None
    email_all: Optional[bool] = None


class TTSRequest(BaseModel):
    text: str
    voice: Literal["female", "male"] = "female"


UPLOAD_DIR = Path(tempfile.gettempdir()) / "disha_uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
ALLOWED = {".csv", ".xlsx", ".xls", ".pdf"}
MAX_BYTES = 10 * 1024 * 1024



# ------------------------------------------------------------------------------------------
def save_uploads(files: Optional[List[UploadFile]]) -> list[str]:
    paths = []
    for f in files or []:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in ALLOWED:
            raise HTTPException(400, f"{f.filename}: only CSV, Excel or PDF statements are supported.")
        folder = UPLOAD_DIR / uuid.uuid4().hex
        folder.mkdir()
        safe = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(f.filename).name)[:80] or f"statement{ext}"
        dest = folder / safe
        with open(dest, "wb") as out:
            shutil.copyfileobj(f.file, out)
        if dest.stat().st_size > MAX_BYTES:
            dest.unlink()
            raise HTTPException(400, f"{f.filename} is larger than 10 MB.")
        paths.append(str(dest))
    return paths


def shape(out: dict, thread_id: str) -> dict:
    """Turn the graph output into one stable JSON shape for the frontend."""
    interrupts = out.get("__interrupt__")
    if interrupts:
        status, question, result = "needs_input", interrupts[0].value, None
    else:
        status, question, result = out.get("status", "ready"), None, out.get("result")
    return jsonable_encoder({
        "thread_id": thread_id, "status": status, "question": question, "result": result,
        "messages": out.get("messages", []), "warnings": out.get("warnings", []),
        "errors": out.get("errors", []),
    })


# ------------------------------------------------------------------------------------------

def create_router(repo: Repo | None = None, checkpointer=None, llm=None, lookup=None, require_auth: bool = False,
                  deliver=None, embedder=None) -> APIRouter:
    """Builds every agent graph and returns one router. Nothing connects to the database until this is called.
    repo / checkpointer: pass your own, or leave None to use DATABASE_URL.
    llm: optional chat model for warmer wording (numbers are always checked).  lookup: optional web-evidence callable for Agent 3."""
    router = APIRouter()
    DSN = ""
    if not repo:
        DSN = default_dsn()
        repo = Repo(DSN)
        print(f"\nStoring your data in: {'Neon over ' + ('HTTPS' if repo.http else 'PostgreSQL') if repo.pg else DSN}\n")
    seed_knowledge(repo)
    embedder = embedder or make_embedder()
    try:
        embed_missing(repo, embedder)
    except Exception:
        pass
    retriever = make_retriever(repo, embedder)
    deliver = deliver or make_deliver(repo)
    secured = APIRouter(dependencies=[Depends(make_guard(repo))] if require_auth else [])
    router.include_router(build_auth_router(repo))

    def who(request: Request, claimed: Optional[str] = None) -> str:
        uid = getattr(request.state, "user_id", None)
        if uid is None:
            return claimed
        if claimed is not None and claimed != uid:
            raise HTTPException(403, "That data belongs to another account.")
        return uid

    def throttle(uid: str, scope: str, n: int, window: int) -> None:
        if require_auth:
            limit(repo, f"{scope}:{uid}", n, window)

    checkpointer = checkpointer or make_checkpointer(DSN, getattr(repo, 'http', False))                   # PostgresSaver on PostgreSQL: paused runs survive restarts
    graph = build_acquisition_graph(repo, llm=llm, checkpointer=checkpointer)   # llm=<chat model> to enable the LLM fallback

    wellness_batch = build_wellness_batch_graph(repo)
    advisor = Advisor(repo, lookup=lookup, knowledge=retriever)

    trust_graph, scan_graph = build_trust_graph(repo, lookup), build_fraud_scan_graph(repo)
    life_respond = build_life_respond_graph(repo)
    pipeline = build_pipeline_graph(repo, deliver)


    @router.get("/config/thresholds")
    def thresholds():
        """Every rule of thumb the numbers rest on, for the 'Why this number?' panel."""
        pc = lambda x: f"{round(x * 100)}%"
        return [
            {"key": "rule_invest", "label": "Invest", "value": f"at most {pc(cfg.INVEST_MAX_SHARE)} of monthly salary", "why": "DISHA's rule for everyone. Includes SIPs you already run."},
            {"key": "rule_ef", "label": "Emergency fund", "value": f"{pc(cfg.EF_MONTHLY_SHARE)} of salary set aside every month", "why": "A fixed minimum, not up for negotiation. Other spending bends first."},
            {"key": "rule_flex", "label": "Personal spending", "value": f"at most {pc(cfg.FLEX_MAX_SHARE)} of salary", "why": "Parties and free spending. What you do not spend builds up month after month and you can use it later."},
            {"key": "rule_needs", "label": "Food, rent, bills", "value": f"about {pc(cfg.NEEDS_TARGET_SHARE)} of salary", "why": f"If yours is higher, DISHA plans to bring it down gradually over about {cfg.NEEDS_GLIDE_MONTHS} months."},
            {"key": "safe_to_save", "label": "Safe to save", "value": pc(cfg.SAFE_SAVE_SHARE), "why": "Share of free cash flow you can put away. The other 20% is a cushion for surprises."},
            {"key": "free_cash_flow", "label": "Free cash flow", "value": "income - fixed - EMI - usual flexible spend", "why": "What is genuinely left each month."},
            {"key": "emi_ratio", "label": "EMI ceiling", "value": pc(cfg.EMI_RATIO_LIMIT) + " of income", "why": "Lenders and planners treat total EMIs above this as a debt trap."},
            {"key": "new_emi", "label": "New EMI size", "value": pc(cfg.EMI_NEW_MAX_FCF_SHARE) + " of free cash flow", "why": "Keeps a new instalment from eating the whole surplus."},
            {"key": "ef_target", "label": "Emergency fund target", "value": f"{cfg.EF_TARGET_MONTHS} months of fixed costs and EMIs ({cfg.EF_TARGET_MONTHS_IRREGULAR} if income is irregular)", "why": "Enough to live through a job gap or a medical bill."},
            {"key": "ef_min", "label": "Minimum before investing", "value": f"{cfg.EF_MIN_MONTHS} months", "why": "Below this, a shock forces you to sell investments or borrow."},
            {"key": "invest", "label": "Investable amount", "value": f"{pc(cfg.INVEST_SHARE)} of free cash flow, at most {pc(cfg.BEGINNER_INVEST_CAP)} of income for beginners", "why": "Leaves room for the unexpected."},
            {"key": "hike", "label": "Salary hike split", "value": f"at most {pc(cfg.HIKE_LIFESTYLE_SHARE)} to lifestyle", "why": "Gaps in emergency fund, insurance and SIP are filled first."},
            {"key": "adherence", "label": "Plan score", "value": f"{cfg.FOLLOWED_MIN}+ followed, {cfg.PARTLY_MIN}-{cfg.FOLLOWED_MIN - 1} partly, below {cfg.PARTLY_MIN} not followed", "why": "50% flexible limits, 40% planned transfers, 10% discipline."},
            {"key": "speculative", "label": "Crypto, forex, trading", "value": f"at most {pc(cfg.SPECULATIVE_CAP_SHARE)} of one month's income", "why": "Only money you can afford to lose, and only when the basics are safe."},
        ]


    @router.get("/health/llm")
    def health_llm():
        return openai_client.probe()


    @router.get("/health")
    def health():
        return {"ok": True}


    @secured.post("/tts")
    def text_to_speech(request: Request, req: TTSRequest):
        uid = who(request) or "anon"
        throttle(uid, "tts", 60, 3600)
        try:
            wav = openai_client.synthesize_speech(req.text, voice=req.voice)
            return Response(content=wav, media_type="audio/wav")
        except AdvisorUnavailable as exc:
            raise HTTPException(503, str(exc))


    @router.post("/jobs/daily")
    def jobs_daily(x_job_token: Optional[str] = Header(None)):
        token = os.getenv("DISHA_JOB_TOKEN")
        if not token or x_job_token != token:
            raise HTTPException(403, "Forbidden.")
        return run_daily(repo, deliver=deliver)


    @secured.post("/consent")
    def consent(request: Request, user_id: str = Form(...)):
        repo.record_consent(who(request, user_id))
        return {"ok": True}


    @secured.post("/onboarding/start")
    def onboarding_start(request: Request, user_id: str = Form(...), form: str = Form(...),
                         files: Optional[List[UploadFile]] = File(None)):
        user_id = who(request, user_id)
        throttle(user_id, "upload", 20, 3600)
        try:
            form_data = json.loads(form)
        except json.JSONDecodeError:
            raise HTTPException(400, "form must be valid JSON")
        paths = save_uploads(files)
        thread_id = f"{user_id}-{uuid.uuid4().hex[:8]}"
        out = graph.invoke({"user_id": user_id, "form_data": form_data, "statement_paths": paths},
                           {"configurable": {"thread_id": thread_id}})
        return shape(out, thread_id)


    @secured.post("/onboarding/resume")
    def onboarding_resume(request: Request, thread_id: str = Form(...), action: str = Form("continue"),
                          files: Optional[List[UploadFile]] = File(None)):
        uid = who(request)
        if uid is not None and not thread_id.startswith(uid + "-"):
            raise HTTPException(403, "That upload session belongs to another account.")
        if action not in ("upload", "continue"):
            raise HTTPException(400, "action must be 'upload' or 'continue'")
        paths = save_uploads(files)
        if action == "upload" and not paths:
            raise HTTPException(400, "Attach at least one file when action is 'upload'.")
        out = graph.invoke(Command(resume={"action": action, "paths": paths}),
                           {"configurable": {"thread_id": thread_id}})
        return shape(out, thread_id)


    @secured.get("/profile/{user_id}")
    def get_profile(request: Request, user_id: str):
        user_id = who(request, user_id)
        apply_due(repo, user_id)
        p = repo.get_profile(user_id)
        if not p:
            raise HTTPException(404, "No profile yet.")
        return jsonable_encoder({
            "persona": p["persona"], "persona_reasons": json.loads(p["persona_reasons"] or "[]"),
            "form": json.loads(p["form_json"]), "profile": json.loads(p["profile_json"] or "null"),
            "signals": json.loads(p["signals_json"] or "null"),
        })


    @secured.delete("/me/{user_id}")
    def delete_me(request: Request, user_id: str):
        repo.delete_user(who(request, user_id))
        return {"deleted": True}


    @secured.get("/statements/{user_id}")
    def statements(request: Request, user_id: str):
        return jsonable_encoder(repo.list_statements(who(request, user_id)))


    @secured.get("/transactions/{user_id}")
    def transactions(request: Request, user_id: str, month: Optional[str] = None, category: Optional[str] = None,
                     limit: int = 500, offset: int = 0):
        return jsonable_encoder(repo.list_transactions(who(request, user_id), month, category, min(limit, 1000), max(offset, 0)))


    @secured.post("/transactions/{tx_id}/category")
    def correct_tx_category(request: Request, tx_id: int, req: CategoryFix):
        uid = who(request, req.user_id)
        if req.category not in {c for c, _ in cfg.CATEGORY_RULES} | {"other", "other_income", "salary"} | cfg.FIXED_CATS | cfg.FLEX_CATS | cfg.SAVING_CATS | cfg.IRREGULAR_CATS | {"loan_emi"}:
            raise HTTPException(400, "Unknown category.")
        row = next((r for r in repo.list_transactions(uid, limit=1000) if r["id"] == tx_id), None)
        kw = rule_keyword(row["narration"]) if row and req.remember else None
        out = repo.correct_category(uid, tx_id, req.category, kw)
        if out is None:
            raise HTTPException(404, "Transaction not found.")
        return out


    @secured.get("/categories")
    def categories(request: Request):
        return sorted({c for c, _ in cfg.CATEGORY_RULES} | cfg.FIXED_CATS | cfg.FLEX_CATS | cfg.SAVING_CATS | cfg.IRREGULAR_CATS | {"loan_emi", "other"})


    @secured.post("/profile/salary")
    def change_salary(request: Request, req: SalaryChange):
        uid = who(request, req.user_id)
        if not repo.get_form(uid):
            raise HTTPException(404, "Complete onboarding first.")
        old = (repo.get_form(uid) or {}).get("monthly_salary")
        repo.update_salary(uid, req.amount, req.effective_from or date.today().isoformat(), "user")
        repo.audit(uid, "acquisition", "salary_updated", {"from": old, "to": req.amount})
        return {"old": old, "new": req.amount, "history": repo.salary_history(uid)}


    @secured.get("/salary-history/{user_id}")
    def salary_hist(request: Request, user_id: str):
        return repo.salary_history(who(request, user_id))


    @secured.get("/engagement/timeline/{user_id}")
    def engagement_timeline(request: Request, user_id: str):
        return jsonable_encoder(adoption_timeline(repo, who(request, user_id)))


    @secured.post("/wellness/run")
    def wellness_run(request: Request, req: RunRequest):
        req.user_id = who(request, req.user_id)
        out = wellness_batch.invoke({"user_id": req.user_id, **({"month": req.month} if req.month else {})})
        if out.get("status") != "ok":
            return jsonable_encoder({"status": out.get("status"), "messages": out.get("messages", [])})
        return jsonable_encoder({"status": "ok", **out["result"]})


    @secured.get("/wellness/summary/{user_id}")
    def wellness_summary(request: Request, user_id: str, month: Optional[str] = None):
        user_id = who(request, user_id)
        ctx = load_context(repo, user_id)
        if ctx is None:
            raise HTTPException(404, "Complete onboarding first.")
        m = compute_metrics(ctx)
        reviews = repo.list_reviews(user_id)
        last = reviews[-1] if reviews else None
        tx = ctx.tx
        months, by_cat, trend = [], [], []
        if tx is not None and len(tx):
            t = tx.copy()
            t["ym"] = t["txn_date"].dt.strftime("%Y-%m")
            months = sorted(t["ym"].unique().tolist())
            sel = month if month in months else months[-1]
            cur = t[t["ym"] == sel]
            by_cat = [{"category": k, "amount": round(float(v), 2)} for k, v in
                      cur[cur["debit"] > 0].groupby("category")["debit"].sum().sort_values(ascending=False).items()]
            for ym in months[-6:]:
                mm = t[t["ym"] == ym]
                trend.append({"month": ym, "income": round(float(mm["credit"].sum()), 2), "spend": round(float(mm["debit"].sum()), 2)})
            month = sel
        return jsonable_encoder({"metrics": m, "health": health_score(m, last["score"] if last else None),
                                 "last_review": last, "plan_month": plan_month_for(ctx),
                                 "active_plan": (repo.get_active_monthly_plan(user_id, plan_month_for(ctx)) or {}).get("plan"),
                                 "months": months, "month": month, "by_category": by_cat, "trend": trend})


    @secured.get("/wellness/coach/{user_id}")
    def wellness_coach(request: Request, user_id: str):
        user_id = who(request, user_id)
        ctx = load_context(repo, user_id)
        if ctx is None:
            raise HTTPException(404, "Complete onboarding first.")
        if not openai_client.available():
            return {"available": False}
        m = compute_metrics(ctx)
        reviews = repo.list_reviews(user_id)
        facts = {"health": health_score(m, reviews[-1]["score"] if reviews else None), "metrics": m,
                 "plan_month": plan_month_for(ctx), "plan": (repo.get_active_monthly_plan(user_id, plan_month_for(ctx)) or {}).get("plan"),
                 "recent_reviews": [{k: r.get(k) for k in ("month", "status", "score", "message", "streak")} for r in reviews[-3:]],
                 "open_fraud_alerts": len(repo.list_fraud_alerts(user_id, "open")), "goals": repo.list_goals(user_id),
                 "pending_life_events": [e["note"] for e in repo.get_events(user_id, status="proposed")][:5],
                 "goals_declared": ctx.form.get("goals", []), "loans": ctx.form.get("loans", [])}
        out = narrate(repo, user_id, "coach", facts,
                      "You are reviewing this person's whole financial position as a strict but fair CA. Return JSON with keys: "
                      "headline (one sentence verdict, honest), status (one of on_track, watch, at_risk), "
                      "priorities (2 to 4 objects with title, why, action, in order of importance and specific to their numbers), "
                      "watch_outs (0 to 3 short strings about risks, for example a goal that is not affordable, a too-high EMI load, a thin emergency fund). "
                      "Do not praise weak numbers. If a goal or commitment is unrealistic on their numbers, say so.",
                      None, as_json=True)
        if out is None:
            return {"available": False}
        return {"available": True, **out}


    @secured.post("/ask")
    def ask(request: Request, req: AskRequest):
        req.user_id = who(request, req.user_id)
        throttle(req.user_id, "ask", 30, 60)
        message = req.message.strip()
        if not message or len(message) > 2000:
            raise HTTPException(400, "Write a question between 1 and 1000 characters.")
        try:
            out = advisor.ask(req.user_id, message)
        except AdvisorUnavailable as e:
            raise HTTPException(503, str(e))
        repo.add_chat(req.user_id, "user", message)
        repo.add_chat(req.user_id, "assistant", out["answer"], out["intent"],
                      {"result": out["result"], "plan_id": out.get("plan_id")})
        return jsonable_encoder({"intent": out["intent"], "answer": out["answer"], "result": out["result"],
                                 "plan_id": out.get("plan_id")})


    @secured.get("/chat/{user_id}")
    def chat_history(request: Request, user_id: str, limit: int = 50):
        return jsonable_encoder(repo.list_chat(who(request, user_id), min(limit, 200)))


    @secured.delete("/chat/{user_id}")
    def chat_clear(request: Request, user_id: str):
        repo.clear_chat(who(request, user_id))
        return {"cleared": True}


    @secured.get("/knowledge/search")
    def knowledge_search(q: str, k: int = 3):
        return jsonable_encoder([{"slug": r["slug"], "title": r["title"], "body": r["body"]} for r in retriever(q[:300], min(k, 5))])


    @secured.get("/plans/{user_id}")
    def list_plans(request: Request, user_id: str, status: Optional[str] = None):
        return jsonable_encoder(repo.list_plans(who(request, user_id), None if status in (None, "all") else status))


    @secured.post("/plans/{plan_id}/accept")
    def accept_plan(request: Request, plan_id: int, req: AcceptRequest):
        row = repo.get_plan(plan_id)
        if not row:
            raise HTTPException(404, "Plan not found.")
        who(request, row["user_id"])
        if row["status"] != "proposed":
            raise HTTPException(409, f"This plan is already {row['status']}.")
        try:
            return jsonable_encoder(apply_plan(repo, plan_id, req.option))
        except KeyError:
            raise HTTPException(404, "Plan not found.")
        except ValueError as e:
            raise HTTPException(400, str(e))


    @secured.post("/plans/{plan_id}/decline")
    def decline_plan(request: Request, plan_id: int):
        row = repo.get_plan(plan_id)
        if not row:
            raise HTTPException(404, "Plan not found.")
        who(request, row["user_id"])
        if row["status"] != "proposed":
            raise HTTPException(409, f"This plan is already {row['status']}.")
        repo.update_plan(plan_id, status="declined")
        repo.audit(row["user_id"], "wellness", f"{row['type']}_declined", {"plan_id": plan_id})
        return {"declined": True}


    @secured.post("/plans/{plan_id}/cancel")
    def cancel_plan_ep(request: Request, plan_id: int, req: CancelRequest):
        row = repo.get_plan(plan_id)
        if not row:
            raise HTTPException(404, "Plan not found.")
        who(request, row["user_id"])
        try:
            return jsonable_encoder(cancel_plan(repo, plan_id, req.mode))
        except ValueError as e:
            raise HTTPException(409, str(e))


    @secured.get("/commitments/{user_id}")
    def commitments(request: Request, user_id: str):
        uid = who(request, user_id)
        apply_due(repo, uid)
        form = repo.get_form(uid)
        if not form:
            raise HTTPException(404, "No profile yet.")
        life = [{"id": p["id"], "title": p["result"].get("title"), "status": p["status"], "created_at": p["created_at"],
                 "cancelled": p["result"].get("cancelled")} for p in repo.list_plans(uid) if p["type"] == "life_plan" and p["status"] in ("accepted", "cancelled")]
        return jsonable_encoder({"items": tracker(form, date.today()), "life_events": life, "goals": repo.list_goals(uid, None),
                                 "edits": repo.get_prefs(uid).get("edits", [])})


    @secured.post("/commitments/check")
    def check_commitment(req: dict):
        m = loan_math(req, date.today())
        if not m:
            raise HTTPException(400, "Enter the amount, rate, months and the month it started.")
        return m


    @secured.post("/profile/edit")
    def profile_edit(request: Request, req: EditRequest):
        uid = who(request, req.user_id)
        try:
            return jsonable_encoder(add_edit(repo, uid, req.section, req.index, req.changes, req.effective_from))
        except ValueError as e:
            raise HTTPException(400, str(e))


    @secured.post("/profile/edit/{edit_id}/cancel")
    def profile_edit_cancel(request: Request, edit_id: str, user_id: str):
        uid = who(request, user_id)
        try:
            return jsonable_encoder(cancel_edit(repo, uid, edit_id))
        except ValueError as e:
            raise HTTPException(409, str(e))


    @secured.get("/plan-reviews/{user_id}")
    def plan_reviews(request: Request, user_id: str):
        return jsonable_encoder(repo.list_reviews(who(request, user_id)))


    @secured.post("/plan-reviews/{review_id}/accept")
    def accept_review_option(request: Request, review_id: int, req: AcceptRequest):
        if not req.option:
            raise HTTPException(400, "option is required (see the review's options).")
        rv = repo.get_review_by_id(review_id)
        if not rv:
            raise HTTPException(404, "Review or options not found.")
        who(request, rv["user_id"])
        try:
            return jsonable_encoder(apply_review_option(repo, review_id, req.option))
        except KeyError:
            raise HTTPException(404, "Review or options not found.")
        except ValueError as e:
            raise HTTPException(400, str(e))


    @secured.get("/monthly-plan/{user_id}/{month}")
    def monthly_plan(request: Request, user_id: str, month: str):
        p = repo.get_active_monthly_plan(who(request, user_id), month)
        if not p:
            raise HTTPException(404, "No plan for that month.")
        return jsonable_encoder(p["plan"])


    @secured.get("/monthly-plans/{user_id}")
    def monthly_plans(request: Request, user_id: str):
        return jsonable_encoder(repo.list_monthly_plans(who(request, user_id)))


    @secured.post("/pipeline/run")
    def pipeline_run(request: Request, req: PipelineRequest):
        req.user_id = who(request, req.user_id)
        throttle(req.user_id, "pipeline", 20, 3600)
        out = pipeline.invoke({"user_id": req.user_id, **({"month": req.month} if req.month else {})})
        return jsonable_encoder(out["result"])


    trust_agent, life_agent = TrustAgent(repo), LifeAgent(repo)

    @secured.post("/trust/chat")
    def trust_chat(request: Request, req: ChatRequest):
        who(request, req.user_id)
        throttle(req.user_id, "trust", 30, 60)
        try:
            return jsonable_encoder(trust_agent.ask(req.user_id, req.message.strip()[:2000]))
        except AdvisorUnavailable as e:
            raise HTTPException(503, str(e))


    @secured.get("/trust/thread/{user_id}")
    def trust_thread(request: Request, user_id: str):
        return jsonable_encoder(with_plan_status(repo.list_chat(who(request, user_id), 60, "trust")))


    @secured.post("/trust/open")
    def trust_open(request: Request, req: ChatRequest):
        who(request, req.user_id)
        throttle(req.user_id, "trust", 30, 60)
        try:
            return jsonable_encoder(trust_agent.opening(req.user_id) or {})
        except AdvisorUnavailable as e:
            raise HTTPException(503, str(e))


    @secured.post("/life/chat")
    def life_chat(request: Request, req: ChatRequest):
        who(request, req.user_id)
        throttle(req.user_id, "life", 30, 60)
        try:
            return jsonable_encoder(life_agent.ask(req.user_id, req.message.strip()[:2000]))
        except AdvisorUnavailable as e:
            raise HTTPException(503, str(e))


    def with_plan_status(rows):
        for r in rows:
            for c in ((r.get("meta") or {}).get("cards") or []):
                if c.get("plan_id"):
                    pl = repo.get_plan(c["plan_id"])
                    c["plan_status"] = pl["status"] if pl else "missing"
        return rows


    @secured.get("/life/thread/{user_id}")
    def life_thread(request: Request, user_id: str):
        return jsonable_encoder(with_plan_status(repo.list_chat(who(request, user_id), 60, "life")))


    @secured.post("/life/open")
    def life_open(request: Request, req: ChatRequest):
        who(request, req.user_id)
        throttle(req.user_id, "life", 30, 60)
        try:
            return jsonable_encoder(life_agent.opening(req.user_id) or {})
        except AdvisorUnavailable as e:
            raise HTTPException(503, str(e))


    @secured.get("/visibility/{user_id}")
    def visibility(request: Request, user_id: str):
        return repo.counts_for_menu(who(request, user_id))


    @secured.post("/trust/check")
    def trust_check(request: Request, req: TrustRequest):
        req.user_id = who(request, req.user_id)
        throttle(req.user_id, "trust", 30, 60)
        query = {k: v for k, v in req.model_dump().items() if k != "user_id" and v is not None}
        res = trust_graph.invoke({"user_id": req.user_id, "query": query})["result"]
        return jsonable_encoder({**res, "answer": render_text(res)})


    @secured.get("/trust/checks/{user_id}")
    def trust_checks(request: Request, user_id: str):
        return jsonable_encoder(repo.list_trust_checks(who(request, user_id)))


    @secured.post("/fraud/scan")
    def fraud_scan(request: Request, req: PipelineRequest):
        req.user_id = who(request, req.user_id)
        return jsonable_encoder(scan_graph.invoke({"user_id": req.user_id})["result"])


    @secured.get("/fraud/alerts/{user_id}")
    def fraud_alerts(request: Request, user_id: str, status: Optional[str] = "open"):
        uid = who(request, user_id)
        alerts = repo.list_fraud_alerts(uid, None if status == "all" else status)
        for a in alerts[:3]:
            a["explanation"] = narrate(repo, uid, "alert", {"kind": a["kind"], "severity": a["severity"], "detail": a["detail"]},
                                       "Explain why this transaction was flagged, what it could mean for this person, and exactly what to do now (for example call the bank, block the card, report at 1930) in plain words.",
                                       "", max_words=60)
        return jsonable_encoder(alerts)


    @secured.post("/fraud/alerts/{alert_id}/resolve")
    def fraud_resolve(request: Request, alert_id: int, req: ResolveAlertRequest):
        req.user_id = who(request, req.user_id)
        a = repo.get_fraud_alert(alert_id)
        if not a or a["user_id"] != req.user_id:
            raise HTTPException(404, "Alert not found.")
        return jsonable_encoder(resolve_alert(repo, alert_id, req.was_me))


    @secured.get("/life/events/{user_id}")
    def life_events(request: Request, user_id: str, status: Optional[str] = "proposed"):
        return jsonable_encoder(repo.get_events(who(request, user_id), status=None if status == "all" else status))


    @secured.post("/life/declare")
    def life_declare(request: Request, req: DeclareRequest):
        req.user_id = who(request, req.user_id)
        try:
            out = life_respond.invoke({"user_id": req.user_id, "mode": "declare", "message": req.message})
        except ValueError as e:
            raise HTTPException(400, str(e))
        return jsonable_encoder({"answer": out["result"].get("summary") or out["answer"], "result": out["result"], "plan_id": out.get("plan_id"), "event_id": out.get("event_id")})


    @secured.post("/life/events/{event_id}/confirm")
    def life_confirm(request: Request, event_id: int, req: EventActionRequest):
        req.user_id = who(request, req.user_id)
        try:
            out = life_respond.invoke({"user_id": req.user_id, "mode": "confirm", "event_id": event_id, "answers": req.answers})
        except ValueError as e:
            raise HTTPException(400, str(e))
        return jsonable_encoder({"answer": out["result"].get("summary") or out["answer"], "result": out["result"], "plan_id": out.get("plan_id")})


    @secured.post("/life/events/{event_id}/dismiss")
    def life_dismiss(request: Request, event_id: int, req: EventActionRequest):
        req.user_id = who(request, req.user_id)
        try:
            out = life_respond.invoke({"user_id": req.user_id, "mode": "dismiss", "event_id": event_id})
        except ValueError as e:
            raise HTTPException(400, str(e))
        return jsonable_encoder({"answer": out["answer"]})


    @secured.get("/notifications/{user_id}")
    def notifications(request: Request, user_id: str, status: Optional[str] = None):
        return jsonable_encoder(repo.list_notifications(who(request, user_id), None if status == "all" else status))


    @secured.post("/notifications/{notification_id}/read")
    def notification_read(request: Request, notification_id: int, req: DeclareRequest):
        req.user_id = who(request, req.user_id)
        mine = {n["id"] for n in repo.list_notifications(req.user_id, limit=500)}
        if notification_id not in mine:
            raise HTTPException(404, "Notification not found.")
        repo.mark_notification(notification_id, "read")
        return {"ok": True}


    @secured.get("/settings/{user_id}")
    def get_settings(request: Request, user_id: str):
        return repo.get_settings(who(request, user_id))


    @secured.put("/settings/{user_id}")
    def put_settings(request: Request, user_id: str, req: SettingsRequest):
        return repo.set_settings(who(request, user_id), {k: v for k, v in req.model_dump().items() if v is not None})


    @secured.get("/goals/{user_id}")
    def goals(request: Request, user_id: str):
        return jsonable_encoder(repo.list_goals(who(request, user_id), None))


    @secured.get("/audit/{user_id}")
    def audit(request: Request, user_id: str, limit: int = 100):
        return jsonable_encoder(repo.list_audit(who(request, user_id), min(limit, 300)))


    @secured.get("/dashboard/{user_id}")
    def dashboard(request: Request, user_id: str):
        user_id = who(request, user_id)
        p = repo.get_profile(user_id)
        ctx = load_context(repo, user_id) if p else None
        out = {"onboarded": p is not None, "consent": repo.has_consent(user_id),
               "persona": p["persona"] if p else None,
               "statements": len(repo.list_statements(user_id)),
               "open_alerts": len(repo.list_fraud_alerts(user_id, "open")),
               "proposed_events": len(repo.get_events(user_id, status="proposed")),
               "unread_notifications": len(repo.list_notifications(user_id, "unread")),
               "pending_plans": len(repo.list_plans(user_id, "proposed")),
               "health": None, "metrics": None, "plan_month": None, "last_statement": None, "adoption": None}
        sts = repo.list_statements(user_id)
        if sts:
            d = max((s_.get("period_end") or "") for s_ in sts)
            out["last_statement"] = d[:7] or None
        if ctx is not None:
            try:
                a = adoption_timeline(repo, user_id)
                out["adoption"] = {"done": a["done"], "total": a["total"], "next": a["next"]}
            except Exception:
                pass
            m = compute_metrics(ctx)
            reviews = repo.list_reviews(user_id)
            f = ctx.form
            out["profile"] = {"name": f.get("name"), "city": f.get("city"), "employment": f.get("employment_type"), "salary": f.get("monthly_salary"),
                              "dependants": f.get("dependants", 0), "earning_since": f.get("earning_start_date")}
            out["goals"] = repo.list_goals(user_id)
            out["menu"] = repo.counts_for_menu(user_id)
            out.update({"metrics": m, "health": health_score(m, reviews[-1]["score"] if reviews else None),
                        "plan_month": plan_month_for(ctx)})
        return jsonable_encoder(out)

    router.include_router(secured)
    return router


def create_app() -> FastAPI:
    app = FastAPI(title="DISHA AI API (5 agents)")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in os.getenv("DISHA_ORIGINS", "http://localhost:3000").split(",")],
                       allow_methods=["*"], allow_headers=["*"])
    app.include_router(create_router(require_auth=os.getenv("DISHA_AUTH", "on") != "off"))
    return app


_app = None


def __getattr__(name):                      # `uvicorn disha.api:app` builds the app on first use, not on import
    global _app
    if name == "app":
        _app = _app or create_app()
        return _app
    raise AttributeError(name)
