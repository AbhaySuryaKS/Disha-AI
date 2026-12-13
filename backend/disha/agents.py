"""Two conversational agents with their own tools: Fraud & Trust and Life Events.
Every word the user reads is written by the model from tool results; every number and every verdict comes from code."""
from __future__ import annotations

import json
import re
from datetime import date

from . import config, openai_client
from .advisor import TOOLS as ADV_TOOLS, Advisor, _tool, NUM, STR
from .db import Repo
from .life.event_plan import plan_life_event
from .openai_client import AdvisorUnavailable
from .trust.scan import scan_transactions
from .wellness.context import compute_metrics, cover_of, floor100, load_context
from .wellness.graph import plan_month_for

SCOPE = ("You only discuss the user's money: spending, saving, investing, loans, insurance, taxes, scams and offers that involve money. "
         "If asked anything else, say in one short sentence that you only handle personal finance and invite a money question. "
         "Never write placeholder or example data; use tool results. Never invent a figure about the user. Reply in the user's language, short and concrete.")

TRUST_SYSTEM = f"""You are DISHA's fraud and trust analyst for people in India. {SCOPE}

Start by finding out what the person's issue is. If their first message is vague (for example "I need help"), ask one short question: is it a suspicious transaction, or an investment / money offer they received.
- Suspicious transactions: call scan_statement, explain each flagged item plainly, say what to do (block, dispute, report at cybercrime.gov.in or call 1930) and ask which ones were theirs.
- An offer (investment, scheme, loan, job fee, crypto, trading app, insurance, chit fund): ask only for what is missing: the organisation's exact name, how much they want you to put in (once or monthly), the returns promised and for how long, and how they were approached. Then call research_organisation to look the organisation up on the web, then call assess_offer with what you found. Never judge an organisation without researching it first.
- assess_offer's verdict is binding. blocked or not_verified means tell the person plainly not to proceed and why, and what proof would change that (a registration number they can check on the regulator's own site). not_now or reduce means explain with their numbers (bank money, emergency cover, how much they can safely put in). can_consider means say it passes the checks, give the largest safe amount, and remind them returns are never guaranteed.
- When the person wants alternatives, call find_alternatives so the options come from the web today; do not repeat the same names every time.
- Never promise safety. Say what you verified and what you could not."""

LIFE_SYSTEM = f"""You are DISHA's life-event advisor for people in India: a sharp chartered accountant who helps someone prepare for, or recover from, anything that changes their money: a wedding, a baby, a move, a job change, a house, a medical bill, a parent's care, a big trip, a business, an accident, studies, a breakup, a loss of income. The person describes it in their own words, past or future. {SCOPE}
- First understand it. Ask at most one or two short questions, only for what you truly need (roughly what it costs or changes, and when). If something is clearly unknown, say what you assume.
- Call get_snapshot to see their real position, then plan_life_event with the numbers. Explain the plan in plain language: how much to set aside each month, which flexible spending to trim and by how much, what comes from the cash cushion, and by when. If decision is not_feasible, say so plainly and give the options from the tool.
- plan_life_event saves a plan the person can approve in the app. Tell them that approving it will update their budget, goals and figures that every later answer uses. Do not say it is applied until they approve.
- Use calculate for any extra arithmetic. Be honest when something is out of reach."""


def _pick(names):
    return [t for t in ADV_TOOLS if t["function"]["name"] in names]


TRUST_TOOLS = _pick({"get_snapshot", "find_transactions", "calculate"}) + [
    _tool("scan_statement", "Scan the user's uploaded statements for suspicious transactions: duplicate charges, unusually large payments, first-time large payees, test charges, odd-hour or repeated small debits. Returns flagged items with reasons."),
    _tool("research_organisation", "Look an organisation, scheme or app up on the live web: registration with SEBI, RBI, IRDAI, MCA or NBFC lists, when it started, regulator warnings, complaints and news.",
          {"name": STR, "claim": STR, "location": STR}, ["name"]),
    _tool("find_alternatives", "Search the web for well-established, regulated options for a need (for example a safe place to put 50000 for 3 years). Returns what the web currently shows, with sources.",
          {"need": STR, "amount": NUM}, ["need"]),
    _tool("assess_offer", "Decide on an offer using research and the user's own finances. Binding verdict: blocked, not_verified, not_now, reduce or can_consider. Fill registered, founded_year, regulator_warning and no_record from the research (null when unknown).",
          {"organisation": STR, "amount": NUM, "frequency": {"type": "string", "enum": ["once", "monthly"]}, "promised_annual_return_pct": NUM,
           "guaranteed": {"type": "boolean"}, "tenure_months": {"type": "integer"}, "registered": {"type": ["boolean", "null"]},
           "founded_year": {"type": ["integer", "null"]}, "regulator_warning": {"type": "boolean"}, "no_record": {"type": "boolean"}},
          ["organisation", "amount", "frequency"]),
]
LIFE_TOOLS = _pick({"get_snapshot", "spending_breakdown", "calculate", "growth_projection", "emi_calculator"}) + [
    _tool("plan_life_event", "Build a plan for a life event described in the user's words and save it for approval. Use timing future with event_date, or past with already_paid and paid_from. Costs and changes are in rupees.",
          {"title": STR, "timing": {"type": "string", "enum": ["future", "past"]}, "event_date": STR, "one_time_cost": NUM, "already_paid": NUM,
           "paid_from": {"type": "string", "enum": ["emergency_fund", "savings", "credit_card", "loan", "family", "none"]},
           "monthly_cost_change": NUM, "income_change_monthly": NUM}, ["title", "timing"]),
]


class _Agent:
    channel = ""
    SYSTEM = ""
    TOOLS: list = []

    def __init__(self, repo: Repo, chat=None, search=None):
        self.repo, self._chat, self._search = repo, chat, search
        self.adv = Advisor(repo, chat=chat)

    def _llm(self, msgs, tools):
        return (self._chat or openai_client.chat)(msgs, tools)

    OPENER = ""

    def opening(self, user_id: str) -> dict | None:
        """The agent speaks first, once, when the thread is empty. Written by the model, not stored as a user message."""
        if self.repo.list_chat(user_id, 1, self.channel):
            return None
        user = self.repo.get_user(user_id) or {}
        msgs = [{"role": "system", "content": self.SYSTEM + f"\n\nThe user's name is {user.get('name') or 'unknown'}."}, {"role": "user", "content": self.OPENER}]
        reply = self._llm(msgs, None)
        text = (reply.get("content") or "").strip()
        if not text:
            raise AdvisorUnavailable("The AI service returned an empty answer. Try again.")
        self.repo.add_chat(user_id, "assistant", text, self.channel, {"cards": []})
        return {"answer": text}

    def ask(self, user_id: str, message: str) -> dict:
        user = self.repo.get_user(user_id) or {}
        hist = [{"role": m["role"], "content": m["content"]} for m in self.repo.list_chat(user_id, 16, self.channel)
                if m["role"] in ("user", "assistant") and m["content"]]
        system = self.SYSTEM + f"\n\nToday is {date.today().isoformat()}. The user's name is {user.get('name') or 'unknown'}."
        msgs = [{"role": "system", "content": system}, *hist, {"role": "user", "content": message}]
        run = {"user_id": user_id, "plan_id": None, "result": None, "used": [], "cards": []}
        for _ in range(8):
            reply = self._llm(msgs, self.TOOLS)
            calls = reply.get("tool_calls")
            if not calls:
                text = (reply.get("content") or "").strip()
                if not text:
                    raise AdvisorUnavailable("The AI service returned an empty answer. Try again.")
                self.repo.add_chat(user_id, "user", message, self.channel)
                self.repo.add_chat(user_id, "assistant", text, self.channel, {"cards": run["cards"], "plan_id": run["plan_id"]})
                return {"answer": text, "cards": run["cards"], "plan_id": run["plan_id"], "result": run["result"], "tools": run["used"]}
            msgs.append({"role": "assistant", "content": reply.get("content"), "tool_calls": calls})
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                    out = self._run(name, args, run)
                except AdvisorUnavailable as e:
                    out = {"error": str(e)}
                except Exception as e:
                    out = {"error": f"{e.__class__.__name__}: {e}"}
                run["used"].append(name)
                msgs.append({"role": "tool", "tool_call_id": c["id"], "name": name, "content": json.dumps(out, default=str)[:9000]})
        raise AdvisorUnavailable("That took too many steps. Please rephrase.")

    def _run(self, name, a, run):
        fn = getattr(self, "t_" + name, None)
        if fn:
            return fn(run["user_id"], a, run)
        return self.adv._run(name, a, run)


class TrustAgent(_Agent):
    channel, SYSTEM, TOOLS = "trust", TRUST_SYSTEM, TRUST_TOOLS
    OPENER = "(The person just opened the Fraud and Trust section. Greet them in one short sentence, say what you can check, and ask what the issue is. Do not use any tools.)"

    def _web(self, prompt):
        return (self._search or openai_client.web_search)(prompt)

    def t_scan_statement(self, uid, a, run):
        ctx = load_context(self.repo, uid)
        if ctx is None or ctx.tx.empty:
            return {"note": "No statements uploaded yet, so there is nothing to scan."}
        found = scan_transactions(ctx.tx, ctx.form.get("monthly_salary") or 0)
        for f in found:
            self.repo.add_fraud_alert(uid, f["txn_hash"], f["kind"], f["severity"], f["detail"])
        run["cards"].append({"type": "scan", "count": len(found)})
        self.repo.audit(uid, "trust", "statement_scanned", {"flagged": len(found)})
        return {"flagged": len(found), "items": [{"severity": f["severity"], "kind": f["kind"], **f["detail"]} for f in found[:12]]}

    def t_research_organisation(self, uid, a, run):
        name = a["name"][:120]
        res = self._web(
            f"Research the Indian organisation, scheme or app named \"{name}\"" + (f" (location: {a['location']})" if a.get("location") else "") +
            (f". It is claimed that: {a['claim'][:300]}" if a.get("claim") else "") +
            ". Find, with sources: whether it is registered with SEBI, RBI, IRDAI, MCA or the NBFC list (give the registration number if found); the year it was founded or launched; "
            "any regulator warnings, SEBI orders, RBI alert list entries, police or consumer complaints, or news about fraud. Be factual and brief. "
            "If you find no reliable record of it, say exactly: no reliable record found. "
            "End with one line of JSON only: {\"registered\": true|false|null, \"founded_year\": number|null, \"regulator_warning\": true|false, \"no_record\": true|false}")
        text = res["text"]
        parsed = {}
        mt = re.search(r"\{[^{}]*\"registered\"[^{}]*\}", text)
        if mt:
            try:
                parsed = json.loads(mt.group(0))
            except ValueError:
                parsed = {}
            text = text.replace(mt.group(0), "").strip()
        run["cards"].append({"type": "research", "organisation": name, "sources": res["sources"]})
        return {"organisation": name, "findings": text, "structured": parsed, "sources": res["sources"]}

    def t_find_alternatives(self, uid, a, run):
        res = self._web(
            f"For an Indian saver, find three or four well-established, regulated options for: {a['need'][:200]}"
            + (f" (amount about {a['amount']:,.0f} rupees)" if a.get("amount") else "") +
            ". For each give the name, the regulator that oversees it, typical current rates or returns if published, the main risk, and a source. Use current information only.")
        run["cards"].append({"type": "alternatives", "sources": res["sources"]})
        return {"options": res["text"], "sources": res["sources"]}

    def t_assess_offer(self, uid, a, run):
        ctx = load_context(self.repo, uid)
        if ctx is None:
            raise ValueError("The user has not completed onboarding yet.")
        m = compute_metrics(ctx)
        reasons, hard = [], []
        age = None
        if a.get("founded_year"):
            age = date.today().year - int(a["founded_year"])
        if a.get("regulator_warning"):
            hard.append("a regulator or authority has warned about it")
        if a.get("no_record"):
            hard.append("no reliable record of it could be found online")
        if a.get("registered") is False:
            hard.append("it is not registered with the regulator that must register it")
        if age is not None and age < 2:
            hard.append(f"it has existed for under 2 years (founded {a['founded_year']})")
        ret = a.get("promised_annual_return_pct")
        if a.get("guaranteed") and ret:
            hard.append("it guarantees returns, which no genuine market-linked product can do")
        elif ret and ret > 24:
            hard.append(f"a promise of {ret:g}% a year is far beyond anything sustainable")
        elif ret and ret > 15:
            reasons.append(f"{ret:g}% a year is high; treat it as risky, not assured")
        verdict, max_amount = None, None
        if hard:
            verdict = "blocked"
        elif a.get("registered") is None:
            verdict = "not_verified"
            reasons.append("its registration could not be confirmed")
        cover = cover_of(m) or 0
        committed = m["committed"]
        liquid = m.get("liquid") or 0
        budget = m["budget"]
        if a.get("frequency") == "monthly":
            max_amount = floor100(min(budget["invest_room"], config.INVEST_SHARE * max(0.0, m["free_cash_flow"])))
        else:
            max_amount = floor100(max(0.0, min(liquid - 3 * committed, 12 * budget["invest_room"])))
        amount = float(a.get("amount") or 0)
        if verdict is None:
            if cover < config.EF_MIN_MONTHS:
                verdict = "not_now"
                reasons.append(f"the money you can reach covers only {cover:.1f} months of commitments; build at least {config.EF_MIN_MONTHS} first")
            elif amount > max_amount:
                verdict = "reduce"
                reasons.append(f"your finances can safely carry up to about ₹{max_amount:,.0f}, not ₹{amount:,.0f}")
            else:
                verdict = "can_consider"
        res = {"organisation": a["organisation"], "verdict": verdict, "binding": verdict != "can_consider", "red_flags": hard, "notes": reasons,
               "amount_asked": amount, "frequency": a.get("frequency"), "max_safe_amount": max_amount, "cover_months": round(cover, 1),
               "liquid_now": round(liquid), "invest_room_monthly": budget["invest_room"]}
        self.repo.add_trust_check(uid, {"organisation": a["organisation"], "amount": amount, "return": ret}, verdict, 1.0 if verdict == "blocked" else 0.5 if verdict != "can_consider" else 0.2, res)
        self.repo.audit(uid, "trust", "offer_assessed", {"organisation": a["organisation"], "verdict": verdict})
        run["cards"].append({"type": "verdict", "organisation": a["organisation"], "verdict": verdict, "max_safe_amount": max_amount})
        return res


class LifeAgent(_Agent):
    channel, SYSTEM, TOOLS = "life", LIFE_SYSTEM, LIFE_TOOLS
    OPENER = "(The person just opened the Life Events section. Greet them in one short sentence and ask what is happening or has happened in their life that affects their money. Do not use any tools.)"

    def t_plan_life_event(self, uid, a, run):
        ctx = load_context(self.repo, uid)
        if ctx is None:
            raise ValueError("The user has not completed onboarding yet.")
        m = compute_metrics(ctx)
        today = date.today()
        res = plan_life_event(m, a, today, plan_month_for(ctx))
        if res.get("needs"):
            return res
        pid = self.repo.add_plan(uid, "life_plan", a, res, "proposed")
        run["plan_id"], run["result"] = pid, res
        run["cards"].append({"type": "life_plan", "plan_id": pid, "decision": res["decision"], "title": res["title"], "numbers": res["numbers"],
                             "changes": res["changes"], "limits": res["monthly_plan_proposal"]["limits"], "savings_target": res["monthly_plan_proposal"]["savings_target"]})
        return {**res, "plan_id": pid, "note": "Saved as a proposal. Nothing changes until the user approves it."}
