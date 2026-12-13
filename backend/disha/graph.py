"""Agent 1: Customer Acquisition / Onboarding agent, built with LangGraph.

Flow
----
START -> consent_gate -> validate_form -> classify_expenses -> save_profile -> ingest
      -> gap_check --(missing months?)--> ask_missing (interrupt, human in the loop) --> ingest ...
      -> compare_declared_actual -> detect_persona -> finalize -> END

Every node is plain Python that reads/writes the shared state. The LLM is optional and is only used
to classify expense labels the keyword rules do not know.
"""
from __future__ import annotations

import os

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from . import config
from .db import Repo
from .ingestion import file_sha256, find_gaps, monthly_actuals, parse_statement
from .schemas import OnboardingForm
from .state import AcquisitionState
from .tools import (classify_expense_label, compare_declared_actual, compute_signals, detect_persona,
                    financial_profile, label_category)

AGENT = "acquisition"


def build_acquisition_graph(repo: Repo, llm=None, checkpointer=None, delete_raw_files: bool = True):
    """Returns a compiled LangGraph. `llm` is optional (any LangChain chat model)."""

    # ------------------------------------------------------------------ 1. consent
    def consent_gate(state: AcquisitionState):
        if repo.has_consent(state["user_id"]):
            return {}
        return {"status": "blocked",
                "messages": ["Before we start, please accept the consent screen: what is read (your form and "
                             "uploaded statements), why, and how to delete your data at any time."]}

    def route_consent(state: AcquisitionState):
        return END if state.get("status") == "blocked" else "validate_form"

    # ------------------------------------------------------------------ 2. validate the form
    def validate_form(state: AcquisitionState):
        uid = state["user_id"]
        try:
            form = OnboardingForm.model_validate({**state["form_data"], "user_id": uid})
        except ValidationError as exc:
            errs = [f"{'.'.join(str(p) for p in e['loc']) or 'form'}: {e['msg']}" for e in exc.errors()]
            return {"status": "invalid", "errors": errs,
                    "messages": ["Some form answers need fixing; nothing was saved."]}

        warnings = []
        total = sum(e.amount_monthly for e in form.expenses)
        emi = sum(l.emi for l in form.loans)
        if total > config.MAX_EXPENSE_TO_SALARY * form.monthly_salary:
            warnings.append(f"Your listed expenses (₹{total:,.0f}) are more than 3x your salary. Please double-check.")
        if emi / form.monthly_salary > config.EMI_RATIO_LIMIT:
            warnings.append(f"EMIs are {emi / form.monthly_salary:.0%} of your income (above the 40% guideline).")
        if total + emi > form.monthly_salary:
            warnings.append("Listed expenses plus EMIs are more than your salary; some numbers may be missing or overstated.")
        return {"form": form.model_dump(mode="json"), "warnings": warnings}

    def route_valid(state: AcquisitionState):
        return END if state.get("status") == "invalid" else "classify_expenses"

    # ------------------------------------------------------------------ 3. fixed / flexible
    def classify_expenses(state: AcquisitionState):
        form = OnboardingForm.model_validate(state["form"])
        rows, confirm = [], []
        for e in form.expenses:
            if e.type:
                typ, src = e.type, "user"
            else:
                typ, src = classify_expense_label(e.label, llm)
            rows.append({"label": e.label, "amount_monthly": e.amount_monthly, "type": typ,
                         "type_source": src, "category": label_category(e.label)})
            if src in ("llm", "default"):
                confirm.append({"label": e.label, "suggested": typ, "source": src})
        msgs = [f"Please confirm: is '{c['label']}' {c['suggested']}?" for c in confirm]
        return {"expenses": rows, "needs_confirmation": confirm, "messages": msgs}

    # ------------------------------------------------------------------ 4. save form
    def save_profile(state: AcquisitionState):
        repo.save_profile(state["user_id"], state["form"], state["expenses"])
        repo.audit(state["user_id"], AGENT, "profile_saved", {"expenses": len(state["expenses"])})
        return {"new_paths": list(state.get("statement_paths", []))}

    # ------------------------------------------------------------------ 5. ingest statements
    def ingest(state: AcquisitionState):
        uid = state["user_id"]
        summary = state.get("ingest_summary") or {"files": []}
        warnings = []
        for p in state.get("new_paths", []):
            name = os.path.basename(p)
            try:
                h = file_sha256(p)
                if repo.statement_exists(uid, h):
                    summary["files"].append({"file": name, "status": "already uploaded, skipped"})
                    continue
                df = parse_statement(p, repo.list_category_rules(uid))
                total, new = repo.add_statement(uid, name, h, df)
                summary["files"].append({"file": name, "status": "ok", "rows": total, "new_rows": new})
            except Exception as exc:                       # one bad file must not kill the run
                summary["files"].append({"file": name, "status": f"error: {exc}"})
                warnings.append(f"Could not read {name}: {exc}")
            finally:
                if delete_raw_files and os.path.exists(p):
                    os.remove(p)                           # privacy: raw statement is never kept
        tx = repo.get_transactions(uid)
        summary["preview"] = {"transactions": len(tx),
                              "from": tx["txn_date"].min().date().isoformat() if len(tx) else None,
                              "to": tx["txn_date"].max().date().isoformat() if len(tx) else None}
        repo.audit(uid, AGENT, "statements_ingested", summary["preview"])
        return {"ingest_summary": summary, "new_paths": [], "warnings": warnings}

    # ------------------------------------------------------------------ 6. gap check (+ human in the loop)
    def gap_check(state: AcquisitionState):
        return {"gaps": find_gaps(repo.get_transactions(state["user_id"]))}

    def route_gaps(state: AcquisitionState):
        g = state["gaps"]
        has_gap = bool(g["missing_months"] or g["balance_breaks"])
        if has_gap and not state.get("gap_acknowledged") and state.get("gap_rounds", 0) < config.MAX_GAP_ROUNDS:
            return "ask_missing"
        return "compare_declared_actual"

    def ask_missing(state: AcquisitionState):
        g = state["gaps"]
        answer = interrupt({                               # pauses the graph; resumed with Command(resume=...)
            "type": "missing_statements",
            "missing_months": g["missing_months"],
            "balance_breaks": len(g["balance_breaks"]),
            "message": (f"I can't see statements for {', '.join(g['missing_months'])}. "
                        if g["missing_months"] else "The running balance does not match between some rows. ")
                       + "Upload them for better advice, or continue without.",
            "resume_with": {"action": "upload", "paths": ["<file>"]},
        })
        rounds = state.get("gap_rounds", 0) + 1
        if isinstance(answer, dict) and answer.get("action") == "upload" and answer.get("paths"):
            return {"new_paths": list(answer["paths"]), "gap_rounds": rounds}
        return {"gap_acknowledged": True, "gap_rounds": rounds,
                "warnings": ["Continuing with missing statements; insights for those months are unavailable."]}

    def route_after_ask(state: AcquisitionState):
        return "ingest" if state.get("new_paths") else "compare_declared_actual"

    # ------------------------------------------------------------------ 7. declared vs actual
    def compare_node(state: AcquisitionState):
        tx = repo.get_transactions(state["user_id"])
        actuals = monthly_actuals(tx)
        return {"actuals": actuals, "comparison": compare_declared_actual(state["expenses"], actuals)}

    # ------------------------------------------------------------------ 8. signals + persona
    def persona_node(state: AcquisitionState):
        form = OnboardingForm.model_validate(state["form"])
        tx = repo.get_transactions(state["user_id"])
        months = int(tx["txn_date"].dt.to_period("M").nunique()) if len(tx) else 0
        salary_credits = int(((tx["category"] == "salary") & (tx["credit"] > 0)).sum()) if len(tx) else 0
        profile = financial_profile(form, state["expenses"])
        signals = compute_signals(form, len(tx), state["actuals"], months, salary_credits, profile)
        persona, reasons = detect_persona(form, signals)

        warnings = []
        detected = state["actuals"].get("avg_income", 0)
        if detected and abs(detected - form.monthly_salary) / form.monthly_salary > 0.10:
            warnings.append(f"You entered a salary of ₹{form.monthly_salary:,.0f} but salary credits in your "
                            f"statements average ₹{detected:,.0f}. Which one should we use?")
        return {"signals": signals, "financial_profile": profile, "warnings": warnings,
                "persona": {"name": persona, "reasons": reasons}}

    # ------------------------------------------------------------------ 9. finalize
    def finalize(state: AcquisitionState):
        uid, persona = state["user_id"], state["persona"]
        has_data = state["signals"]["tx_count"] > 0
        is_new = persona["name"] == "Newcomer"
        next_agent = "wellness.new_earner_setup" if is_new else "wellness.monthly_check"
        repo.save_persona(uid, persona["name"], persona["reasons"])
        repo.save_derived(uid, state["financial_profile"], state["signals"])
        repo.audit(uid, AGENT, "persona_assigned", persona)

        messages = []
        if not has_data:
            messages.append("Profile saved. Upload your statements (CSV or Excel) to unlock spending insights.")
        flagged = [c for c in state.get("comparison", []) if c["flagged"]]
        messages += [c["message"] for c in flagged]

        result = {
            "status": "ready",
            "persona": persona,
            "profile": {**state["financial_profile"], "ready": True},
            "signals": state["signals"],
            "statement_preview": (state.get("ingest_summary") or {}).get("preview"),
            "missing_months": state.get("gaps", {}).get("missing_months", []),
            "declared_vs_actual": state.get("comparison", []),
            "needs_confirmation": state.get("needs_confirmation", []),
            "is_new_earner": is_new,
            "next_agent": next_agent,
        }
        return {"status": "ready", "is_new_earner": is_new, "next_agent": next_agent,
                "messages": messages, "result": result}

    # ------------------------------------------------------------------ wiring
    g = StateGraph(AcquisitionState)
    g.add_node("consent_gate", consent_gate)
    g.add_node("validate_form", validate_form)
    g.add_node("classify_expenses", classify_expenses)
    g.add_node("save_profile", save_profile)
    g.add_node("ingest", ingest)
    g.add_node("gap_check", gap_check)
    g.add_node("ask_missing", ask_missing)
    g.add_node("compare_declared_actual", compare_node)
    g.add_node("detect_persona", persona_node)
    g.add_node("finalize", finalize)

    g.add_edge(START, "consent_gate")
    g.add_conditional_edges("consent_gate", route_consent, ["validate_form", END])
    g.add_conditional_edges("validate_form", route_valid, ["classify_expenses", END])
    g.add_edge("classify_expenses", "save_profile")
    g.add_edge("save_profile", "ingest")
    g.add_edge("ingest", "gap_check")
    g.add_conditional_edges("gap_check", route_gaps, ["ask_missing", "compare_declared_actual"])
    g.add_conditional_edges("ask_missing", route_after_ask, ["ingest", "compare_declared_actual"])
    g.add_edge("compare_declared_actual", "detect_persona")
    g.add_edge("detect_persona", "finalize")
    g.add_edge("finalize", END)

    return g.compile(checkpointer=checkpointer or InMemorySaver())
