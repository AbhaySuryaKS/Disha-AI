"""Agent 3: Fraud & Trust, built with LangGraph.  Two graphs:

1. TRUST graph (scheme / platform / crypto checker):
      parse_query -> rules -> registry_lookup -> alternatives -> persist -> finalize

2. FRAUD-SCAN graph (after each statement upload, and on demand):
      load_transactions -> detect -> persist_alerts -> notify -> finalize
"""
from __future__ import annotations

import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from ..db import Repo
from ..narrator import narrate
from ..wellness.context import compute_metrics, floor100, load_context
from . import rules
from .registry import ensure_seed
from . import render as _render  # noqa: F401  (registers the answer templates)
from .scan import ACTIONS_NOT_ME, scan_transactions

AGENT = "trust"
ALT_FOR = {"investment_scheme": ["alt_fd_rd", "alt_govt_savings", "alt_debt", "alt_index_sip"],
           "crypto": ["alt_index_sip", "alt_govt_savings"], "forex_trading": ["alt_stocks", "alt_index_sip"],
           "tip_group": ["alt_stocks", "alt_index_sip"], "loan_app": ["alt_loan"], "task_job": [], "kyc_phishing": [],
           "unknown": ["alt_fd_rd", "alt_index_sip"]}
REPORT = [{"what": "Lost money or shared an OTP/PIN", "do": "Call 1930 and report at cybercrime.gov.in right away; tell your bank."},
          {"what": "Investment fraud by a broker/adviser/fund", "do": "File a complaint on SEBI's SCORES portal."},
          {"what": "Unauthorised deposit scheme or lender", "do": "Report on RBI's Sachet portal."}]
CRYPTO_NOTE = ("Crypto is not illegal in India, but no regulator protects you if a platform or coin collapses, prices swing wildly, "
               "and gains are taxed at a flat rate with TDS (check the current rules). Nobody can honestly tell you whether a coin "
               "will be worth it, so I will not predict that.")


# -------------------------------------------------------------------------------------------------
def extract_query(message: str) -> dict:
    url = re.search(r"(https?://\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|in|io|xyz|top|co|org|net|app|click|online|site|vip|live|shop|link|club)\b\S*)", message, re.I)
    reg = re.search(r"\b(INZ\d{9}|INH\d{9}|INA\d{9}|INP\d{9}|ARN[- ]?\d{3,7}|[BN]-\d{2}\.\d{5})\b", message, re.I)
    name = re.search(r"[\"“']([^\"”']{3,60})[\"”']", message)
    return {"description": message, "url": url.group(0).rstrip(".,)") if url else None,
            "reg_no": reg.group(0) if reg else None, "name": name.group(1) if name else None}


class TrustState(TypedDict, total=False):
    user_id: str
    query: dict                  # {description, url?, reg_no?, name?, promised_return?, period?}
    assessment: dict
    evidence: list
    alternatives: list
    result: dict
    check_id: int


def build_trust_graph(repo: Repo, lookup=None):
    """lookup: optional callable (name, domain) -> [{title, url, snippet}] (web search, regulator API...).
    Evidence is shown to the user as 'what I found', but it never changes the score by itself."""
    ensure_seed(repo)

    def parse_query(state: TrustState):
        q = dict(state["query"])
        if not q.get("url") or not q.get("reg_no"):
            ex = extract_query(q.get("description", ""))
            q = {**ex, **{k: v for k, v in q.items() if v}}
        return {"query": q}

    def run_rules(state: TrustState):
        official = {d: e["name"] for e in repo.registry("official_site") for d in e["domains"]}
        q = state["query"]
        a = rules.assess(q.get("description", ""), q.get("url"), q.get("reg_no"), official, q.get("promised_return"), q.get("period"))
        return {"assessment": a}

    def registry_lookup(state: TrustState):
        q, a = state["query"], state["assessment"]
        ev = []
        if lookup and (q.get("name") or q.get("url")):
            try:
                ev = list(lookup(q.get("name"), (a.get("domain_check") or {}).get("domain")))[:5]
            except Exception:
                ev = []
        return {"evidence": ev}

    def alternatives(state: TrustState):
        kinds = state["assessment"]["kinds"]
        wanted = []
        for k in kinds:
            wanted += [x for x in ALT_FOR.get(k, []) if x not in wanted]
        alts = []
        for kind in wanted:
            alts += [{"name": r["name"], "regulator": r["regulator"], "note": r["note"], "url": r["source_url"],
                      "verified_on": r["verified_on"]} for r in repo.registry(kind)]
        return {"alternatives": alts[:6]}

    def persist(state: TrustState):
        a = state["assessment"]
        regulators = {rc for rc in [(a.get("registration_check") or {}).get("regulator")] if rc}
        if a["claims_regulator"] and not regulators:
            regulators |= {"SEBI", "RBI"}
        if "crypto" in a["kinds"]:
            regulators |= {"MCA"}
        if a["kinds"] in (["loan_app"], ["kyc_phishing"], ["task_job"]):
            regulators = {"RBI"} if "loan_app" in a["kinds"] else {"BANK"} if "kyc_phishing" in a["kinds"] else {"JOB"}
        if {"investment_scheme", "tip_group", "forex_trading"} & set(a["kinds"]):
            regulators |= {"SEBI"}
        if not regulators:                                     # unclear what it is: give the general checks
            regulators = {"SEBI", "RBI"}
        how = [rules.GUIDE[r] for r in sorted(regulators) if r in rules.GUIDE]
        cap, cap_reason = None, None
        if {"crypto", "forex_trading", "tip_group"} & set(a["kinds"]):
            cap, cap_reason = 0.0, "I could not load your finances."
            ctx = load_context(repo, state["user_id"])
            if ctx:
                m = compute_metrics(ctx)
                ok = (m["ef_months"] or 0) >= 3 and not repo.get_latest_plan(state["user_id"], "recovery", "active")
                cap = floor100(0.05 * m["income"]) if ok else 0.0
                cap_reason = (f"At most {cap:,.0f} a month, only money you can afford to lose completely." if ok else
                              "Not now: your emergency fund is below 3 months or you are recovering from an expense.")
        res = {"type": "trust", "verdict": a["verdict"], "risk_score": a["risk_score"], "flags": a["flags"], "kinds": a["kinds"],
               "returns": a["returns"], "domain_check": a["domain_check"], "registration_check": a["registration_check"],
               "how_to_verify": how, "alternatives": state["alternatives"], "evidence": state.get("evidence", []),
               "speculative_cap": cap, "speculative_cap_reason": cap_reason,
               "crypto_note": CRYPTO_NOTE if "crypto" in a["kinds"] else None, "report_channels": REPORT,
               "name": state["query"].get("name")}
        res["summary"] = narrate(repo, state["user_id"], "trust", {k: res[k] for k in ("verdict", "risk_score", "flags", "kinds", "returns", "domain_check", "registration_check", "speculative_cap", "speculative_cap_reason")} | {"name": state["query"].get("name"), "claim": state["query"].get("description", "")[:400]},
                                 "Explain this scheme check to the person: give the verdict first, the two or three flags that matter most in plain words, how much (if anything) they could consider risking given their finances, and the one thing to do next. Never call it safe unless the facts say so.",
                                 f"Verdict: {a['verdict']}. Risk score {a['risk_score']}.", max_words=100)
        cid = repo.add_trust_check(state["user_id"], {k: v for k, v in state["query"].items() if k != "description"} |
                                   {"description": state["query"].get("description", "")[:500]}, a["verdict"], a["risk_score"], res)
        repo.audit(state["user_id"], AGENT, "trust_check", {"verdict": a["verdict"], "score": a["risk_score"]})
        return {"result": res, "check_id": cid}

    g = StateGraph(TrustState)
    for n, f in [("parse_query", parse_query), ("rules", run_rules), ("registry_lookup", registry_lookup),
                 ("alternatives", alternatives), ("persist", persist)]:
        g.add_node(n, f)
    g.add_edge(START, "parse_query")
    g.add_edge("parse_query", "rules")
    g.add_edge("rules", "registry_lookup")
    g.add_edge("registry_lookup", "alternatives")
    g.add_edge("alternatives", "persist")
    g.add_edge("persist", END)
    return g.compile()


# -------------------------------------------------------------------------------------------------
class ScanState(TypedDict, total=False):
    user_id: str
    alerts: list
    new_alerts: list
    result: dict


def build_fraud_scan_graph(repo: Repo):
    def detect(state: ScanState):
        tx = repo.get_transactions(state["user_id"])
        form = repo.get_form(state["user_id"]) or {}
        return {"alerts": scan_transactions(tx, float(form.get("monthly_salary") or 0))}

    def persist_alerts(state: ScanState):
        new = []
        for a in state["alerts"]:
            aid = repo.add_fraud_alert(state["user_id"], a["txn_hash"], a["kind"], a["severity"], a["detail"])
            if aid:
                new.append({**a, "id": aid})
        return {"new_alerts": new}

    def notify(state: ScanState):
        for a in state["new_alerts"]:
            if a["severity"] == "high":
                d = a["detail"]
                repo.add_notification(state["user_id"], "fraud_alert", "Was this payment you?",
                                      f"{d['date']}: {d['narration']} ({d['debit'] or d['credit']:,.0f}). {d['why']}",
                                      {"alert_id": a["id"]}, dedupe_key=f"fraud:{a['id']}")
        return {}

    def finalize(state: ScanState):
        open_ = repo.list_fraud_alerts(state["user_id"], "open")
        by_sev = {s: sum(1 for a in open_ if a["severity"] == s) for s in ("high", "medium", "low")}
        return {"result": {"type": "fraud_scan", "new": len(state["new_alerts"]), "open": len(open_), "by_severity": by_sev,
                           "alerts": open_[:20]}}

    g = StateGraph(ScanState)
    for n, f in [("detect", detect), ("persist_alerts", persist_alerts), ("notify", notify), ("finalize", finalize)]:
        g.add_node(n, f)
    g.add_edge(START, "detect")
    g.add_edge("detect", "persist_alerts")
    g.add_edge("persist_alerts", "notify")
    g.add_edge("notify", "finalize")
    g.add_edge("finalize", END)
    return g.compile()


def resolve_alert(repo: Repo, alert_id: int, was_me: bool) -> dict:
    a = repo.get_fraud_alert(alert_id)
    if not a:
        raise ValueError("Unknown alert.")
    repo.set_alert_status(alert_id, "dismissed_mine" if was_me else "reported_not_me")
    repo.audit(a["user_id"], AGENT, "alert_resolved", {"alert_id": alert_id, "was_me": was_me})
    return {"alert_id": alert_id, "status": "dismissed_mine" if was_me else "reported_not_me",
            "next_steps": [] if was_me else ACTIONS_NOT_ME}
