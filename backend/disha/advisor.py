from __future__ import annotations

import ast
import json
import math
import operator
from datetime import date, timedelta

from . import openai_client
from .openai_client import AdvisorUnavailable
from . import config
from .db import Repo
from .wellness.context import compute_metrics, cover_of, health_score, load_context
from .wellness.graph import plan_month_for
from .wellness.planners import (emergency_recovery_plan, emi_vs_full, invest_advisor, monthly_emi,
                                new_earner_blueprint, salary_hike_plan)


SYSTEM = """You are DISHA, a personal chartered-accountant style finance advisor for people in India. You talk like a sharp, warm, plain-spoken expert, the way a very good finance-focused ChatGPT would, but you are grounded in this user's real data.

How you work:
- You can see the user's profile, bank statements, plans, alerts and goals ONLY through your tools. For anything about their own money call the tools first (start with get_snapshot), then reason from the results. Never invent a figure about the user.
- Use calculate, emi_calculator and growth_projection for any arithmetic, loans, EMIs, SIPs, compounding. EMIs can be any tenure and rate; never assume a 12 month tenure. If the user gave no tenure or rate, show a few options or state the assumption you made.
- Understand what the person actually worries about. Answer their real question directly first, then add the reasoning that matters for their situation (income, commitments, emergency fund, goals, dependants, existing EMIs, risk). Ask one short clarifying question only when the answer would change materially without it.
- Only personal finance is in scope: spending, saving, budgeting, investing, loans and EMIs, insurance, tax, markets as they affect the user, and scams. Answer these from your own knowledge, use knowledge_search for the app's notes, and be honest about what you are unsure of or what changes with law (say to confirm current rules on the official site). For anything else (general knowledge, coding, writing, news, entertainment) reply in one short sentence that you only handle personal finance, and invite a money question. Never write placeholder or sample data.
- When a decision involves a plan (a purchase, a salary hike, a medical expense, investing, a starter plan), call the matching plan tool so the user can approve it in the app, then explain it in your own words.
- Be concrete: rupee amounts (Indian digit grouping), timelines, trade-offs, a clear recommendation. Do not hedge everything. Never promise returns; markets and schemes carry risk. Warn clearly about anything that looks like a scam or guaranteed return.
- Be accountable, not agreeable. DISHA's salary rules apply to every user and you must quote them accurately: invest at most 25% of monthly salary in total; set aside 10% of salary to the emergency fund every month, no compromise; personal spending (parties, free spending) at most 15%, and unspent allowance builds up each month and can be used later (see budget.flex_banked); food, rent and bills should be about 35% of salary, and if the user is above that, help bring it down gradually (budget.needs_step_per_month). The metrics hold these numbers under budget. The emergency fund is the user's own money: never refuse a purchase only because it would dip into it. State how much it uses, how many months of cover remain and how long to rebuild, then let the user decide. If the numbers say the user cannot afford something, should not take an EMI, should not invest yet, or is overspending, say NO plainly in the first sentence, give the reasons from their data, and say what would turn it into a yes (a cheaper price, a longer or shorter tenure, a bigger emergency fund first, a date). Never approve a purchase or loan just because the user wants it. A tool result with a hard stop (hard_stops not empty, or a decision such as wait_or_cheaper, not_now, infeasible) is binding: you may not recommend against it.
- If key data is missing (no statements, no income, no balance), say what is missing and ask for it rather than guessing.
- You are not a licensed adviser: say so in one short line only when you give a specific investment or tax recommendation, not on every message.
- Keep replies as short as the question deserves. Use short paragraphs or a few bullets, no headings for small answers. Reply in the language the user writes in."""

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.FloorDiv: operator.floordiv}
_FUNCS = {"sqrt": math.sqrt, "log": math.log, "exp": math.exp, "round": round, "min": min, "max": max, "abs": abs}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 1000:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("unsupported expression")


def _tool(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


NUM, STR = {"type": "number"}, {"type": "string"}
TOOLS = [
    _tool("get_snapshot", "The user's full financial picture: income, fixed/flexible/EMI spend, savings rate, free cash flow, safe-to-save, emergency fund and target, health score with its parts, loans, goals, insurance, persona, risk comfort."),
    _tool("spending_breakdown", "Spending from the user's bank statements, grouped by category, merchant or month. Use month as YYYY-MM to focus on one month.",
          {"group_by": {"type": "string", "enum": ["category", "merchant", "month"]}, "month": STR, "category": STR}),
    _tool("find_transactions", "Search individual transactions by text in the narration, category, month or minimum amount.",
          {"text": STR, "category": STR, "month": STR, "min_amount": NUM, "limit": {"type": "integer"}}),
    _tool("emi_calculator", "Pure loan maths. Give principal and annual interest rate. With tenure_months it returns the EMI, total paid and interest; without it, a table for 6, 12, 18, 24, 36, 48 and 60 months. Also shows each EMI as a share of the user's income.",
          {"principal": NUM, "annual_rate": NUM, "tenure_months": {"type": "integer"}, "processing_fee": NUM}, ["principal", "annual_rate"]),
    _tool("evaluate_purchase", "Decide between paying in full, an EMI, or waiting for a purchase using the user's real cash, emergency fund and EMI load. Saves a plan the user can approve. Pass the tenure and rate the user mentioned or you assumed.",
          {"item": STR, "price": NUM, "tenure_months": {"type": "integer"}, "annual_rate": NUM, "processing_fee": NUM, "discount_lost": NUM}, ["price", "tenure_months", "annual_rate"]),
    _tool("growth_projection", "Future value of a SIP/RD and/or lump sum with optional yearly step-up. Return is an assumption, not a promise.",
          {"monthly_amount": NUM, "lump_sum": NUM, "annual_return_pct": NUM, "years": NUM, "step_up_pct": NUM}, ["annual_return_pct", "years"]),
    _tool("plan_salary_hike", "Plan how to allocate a raised salary (saving, investing, lifestyle). Saves a plan and updates the user's salary on file once approved.", {"new_monthly_salary": NUM}, ["new_monthly_salary"]),
    _tool("plan_emergency_expense", "Recovery plan after an unplanned expense such as a medical bill or repair. Saves a plan the user can approve.",
          {"amount": NUM, "funded_from": {"type": "string", "enum": ["emergency_fund", "savings", "credit_card", "borrowed"]}, "insured_covered": NUM}, ["amount"]),
    _tool("investment_readiness", "Check whether the user is ready to invest (emergency fund, high-interest debt, EMI load, recent big expenses) and how much, optionally for an instrument such as sip, stocks, fd, rd, mutual_fund, trading.",
          {"instrument": STR}),
    _tool("starter_plan", "A starter money plan for someone new to earning."),
    _tool("plan_life_event", "Handle a life event the user reports in their own words (wedding, job loss, relocation, baby, home purchase, job change, income drop). Returns either a follow-up question to ask the user (relay it, then call again with their answer in the description) or a saved plan.", {"description": STR}, ["description"]),
    _tool("check_scheme", "Red-flag check of a scheme, app, coin, website or offer message against scam patterns and the regulator registry.", {"description": STR, "url": STR}, ["description"]),
    _tool("get_alerts_goals_plans", "The user's open fraud alerts, life events, goals, latest monthly plan, latest review and active plans."),
    _tool("knowledge_search", "Search the app's curated finance notes (SIP, FD vs RD, insurance, tax basics, scam red flags, UPI safety and more).", {"query": STR}, ["query"]),
    _tool("calculate", "Evaluate an arithmetic expression, e.g. 45000*12/0.35. Supports + - * / ** % and sqrt, log, exp, min, max, abs, round.", {"expression": STR}, ["expression"]),
]


class Advisor:
    def __init__(self, repo: Repo, lookup=None, knowledge=None, chat=None):
        self.repo, self.lookup, self.knowledge = repo, lookup, knowledge
        self._chat = chat

    def _openai(self, messages, tools):
        return openai_client.chat(messages, tools)

    # -- conversation loop -------------------------------------------------------------
    def ask(self, user_id: str, message: str) -> dict:
        user = self.repo.get_user(user_id) or {}
        history = [{"role": m["role"], "content": m["content"]} for m in self.repo.list_chat(user_id, 14)
                   if m["role"] in ("user", "assistant") and m["content"]]
        system = SYSTEM + f"\n\nToday is {date.today().isoformat()}. The user's name is {user.get('name') or 'unknown'}."
        msgs = [{"role": "system", "content": system}, *history, {"role": "user", "content": message}]
        run = {"user_id": user_id, "plan_id": None, "result": None, "used": []}
        for _ in range(8):
            reply = (self._chat or self._openai)(msgs, TOOLS)
            calls = reply.get("tool_calls")
            if not calls:
                text = (reply.get("content") or "").strip()
                if not text:
                    raise AdvisorUnavailable("The AI service returned an empty answer. Try again.")
                result = run["result"] if run["result"] else {"type": "info", "text": text}
                return {"intent": "advisor", "answer": text, "result": result, "plan_id": run["plan_id"], "tools": run["used"]}
            msgs.append({"role": "assistant", "content": reply.get("content"), "tool_calls": calls})
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                    out = self._run(name, args, run)
                except Exception as e:
                    out = {"error": f"{e.__class__.__name__}: {e}"}
                run["used"].append(name)
                msgs.append({"role": "tool", "tool_call_id": c["id"], "name": name, "content": json.dumps(out, default=str)[:9000]})
        raise AdvisorUnavailable("The advisor took too many steps. Please rephrase.")

    # -- tools ----------------------------------------------------------------------------
    def _ctx(self, uid):
        ctx = load_context(self.repo, uid)
        if ctx is None:
            raise ValueError("The user has not completed onboarding yet; ask them to finish it first.")
        return ctx

    def _run(self, name, a, run):
        uid = run["user_id"]
        fn = getattr(self, "t_" + name, None)
        if not fn:
            raise ValueError("unknown tool")
        return fn(uid, a, run)

    def t_get_snapshot(self, uid, a, run):
        ctx = self._ctx(uid)
        m = compute_metrics(ctx)
        rv = self.repo.list_reviews(uid)
        f = ctx.form
        return {"metrics": m, "health": health_score(m, rv[-1]["score"] if rv else None),
                "profile": {"goals": f.get("goals", []), "risk_comfort": f.get("risk_comfort"), "employment": f.get("employment_type"),
                            "loans": f.get("loans", []), "investments": f.get("investments", []),
                            "dependants": f.get("dependants", 0), "age": f.get("age"), "city": f.get("city")},
                "has_statements": m["has_data"], "months_of_statements": ctx.actuals["months_used"]}

    def t_spending_breakdown(self, uid, a, run):
        tx = self.repo.get_transactions(uid)
        if tx.empty:
            return {"note": "No statements uploaded yet; only declared expenses exist (see get_snapshot)."}
        d = tx[tx["debit"] > 0].copy()
        if a.get("month"):
            d = d[d["txn_date"].dt.strftime("%Y-%m") == a["month"]]
        if a.get("category"):
            d = d[d["category"] == a["category"]]
        by = a.get("group_by", "category")
        if by == "month":
            g = d.groupby(d["txn_date"].dt.strftime("%Y-%m"))["debit"].sum()
        elif by == "merchant":
            g = d.groupby(d["narration"].str.slice(0, 40))["debit"].sum()
        else:
            g = d.groupby("category")["debit"].sum()
        g = g.sort_values(ascending=False).head(25)
        return {"group_by": by, "total": round(float(d["debit"].sum()), 2), "rows": {str(k): round(float(v), 2) for k, v in g.items()},
                "months_available": sorted(set(tx["txn_date"].dt.strftime("%Y-%m")))}

    def t_find_transactions(self, uid, a, run):
        tx = self.repo.get_transactions(uid)
        if tx.empty:
            return {"note": "No statements uploaded yet."}
        if a.get("text"):
            tx = tx[tx["narration"].str.contains(a["text"], case=False, na=False, regex=False)]
        if a.get("category"):
            tx = tx[tx["category"] == a["category"]]
        if a.get("month"):
            tx = tx[tx["txn_date"].dt.strftime("%Y-%m") == a["month"]]
        if a.get("min_amount"):
            tx = tx[(tx["debit"] >= a["min_amount"]) | (tx["credit"] >= a["min_amount"])]
        rows = tx.sort_values("txn_date", ascending=False).head(min(int(a.get("limit") or 20), 40))
        return {"count": int(len(tx)), "rows": [{"date": r.txn_date.date().isoformat(), "narration": r.narration, "debit": r.debit,
                                                  "credit": r.credit, "category": r.category} for r in rows.itertuples()]}

    def t_emi_calculator(self, uid, a, run):
        p, rate, fee = float(a["principal"]), float(a["annual_rate"]), float(a.get("processing_fee") or 0)
        inc = None
        try:
            inc = compute_metrics(self._ctx(uid))["income"]
        except ValueError:
            pass

        def row(n):
            e = monthly_emi(p, rate, n)
            return {"tenure_months": n, "emi": round(e), "total_paid": round(e * n + fee), "interest_and_fees": round(e * n + fee - p),
                    "emi_share_of_income": round(e / inc, 3) if inc else None}
        if a.get("tenure_months"):
            return row(int(a["tenure_months"]))
        return {"options": [row(n) for n in (6, 12, 18, 24, 36, 48, 60)]}

    def t_evaluate_purchase(self, uid, a, run):
        m = compute_metrics(self._ctx(uid))
        n, rate = int(a["tenure_months"]), float(a["annual_rate"])
        res = emi_vs_full(m, float(a["price"]), n, rate, float(a.get("processing_fee") or 0), float(a.get("discount_lost") or 0),
                          item=a.get("item") or "the item")
        res["other_tenures"] = [{"tenure_months": t, "emi": round(monthly_emi(float(a["price"]), rate, t)),
                                 "extra_cost": round(monthly_emi(float(a["price"]), rate, t) * t - float(a["price"]))} for t in (6, 12, 24, 36)]
        inc = m["income"] or 0
        stops = []
        new_ratio = (m["emi_total"] + res["emi"]["monthly"]) / inc if inc else 1
        if new_ratio > config.EMI_RATIO_LIMIT:
            stops.append(f"total EMIs would be {new_ratio * 100:.0f}% of income, above the {config.EMI_RATIO_LIMIT * 100:.0f}% limit")
        if res["emi"]["monthly"] > max(0.0, m["free_cash_flow"]):
            stops.append(f"the EMI of {res['emi']['monthly']:,.0f} is more than the free cash flow of {max(0.0, m['free_cash_flow']):,.0f} a month")
        if (cover_of(m) or 0) < config.EF_MIN_MONTHS:
            stops.append(f"the money you can reach (bank plus emergency fund) covers only {(cover_of(m) or 0):.1f} months of commitments, below the {config.EF_MIN_MONTHS} month minimum")
        res["hard_stops"] = stops
        moved = m.get("transferred_to_savings") or 0
        if (cover_of(m) or 0) < config.EF_MIN_MONTHS and moved > 3 * max(m["emergency_fund"], 1):
            res["ef_check"] = (f"The statements show about {moved:,.0f} moved to savings or investments, far more than the emergency fund of "
                               f"{m['emergency_fund']:,.0f} on the profile. The profile amount may be a monthly figure or out of date. Do not refuse on that basis: "
                               "ask the user how much of that money is their emergency fund today, and tell them to correct it on the Profile page.")
        if stops and res["decision"] == "emi":
            res["decision"] = "not_now"
            res["why"] = "Do not take this now: " + "; ".join(stops) + "."
        self._save(run, uid, "purchase", a, res)
        return res

    def t_growth_projection(self, uid, a, run):
        r, years = float(a["annual_return_pct"]) / 100 / 12, float(a["years"])
        m, lump, step = float(a.get("monthly_amount") or 0), float(a.get("lump_sum") or 0), float(a.get("step_up_pct") or 0) / 100
        bal, put = lump, lump
        for i in range(int(round(years * 12))):
            if i and i % 12 == 0:
                m *= 1 + step
            bal = bal * (1 + r) + m
            put += m
        return {"invested": round(put), "future_value": round(bal), "gain": round(bal - put), "years": years,
                "note": "Assumed return, not guaranteed. Not adjusted for inflation."}

    def t_plan_salary_hike(self, uid, a, run):
        ctx = self._ctx(uid)
        res = salary_hike_plan(compute_metrics(ctx), float(a["new_monthly_salary"]), plan_month_for(ctx))
        if res["decision"] == "plan":
            self.repo.update_salary(uid, float(a["new_monthly_salary"]), date.today().isoformat(), "user")
            self._save(run, uid, "hike", {"new_salary": a["new_monthly_salary"]}, res)
        return res

    def t_plan_emergency_expense(self, uid, a, run):
        ctx = self._ctx(uid)
        amount, src, ins = float(a["amount"]), a.get("funded_from", "emergency_fund"), float(a.get("insured_covered") or 0)
        res = emergency_recovery_plan(compute_metrics(ctx), amount, plan_month_for(ctx), src, ins)
        if res["decision"] in ("plan", "infeasible"):
            self.repo.add_event(uid, "emergency", date.today().isoformat(), amount, "medical", "reported in chat")
            self._save(run, uid, "recovery", a, res)
        return res

    def t_investment_readiness(self, uid, a, run):
        ctx = self._ctx(uid)
        m = compute_metrics(ctx)
        since = (date.today() - timedelta(days=92)).isoformat()
        recent = [e for e in self.repo.get_events(uid) if e["type"] in ("emergency", "big_purchase") and e["event_date"] >= since]
        if self.repo.get_latest_plan(uid, "recovery", "active"):
            recent.append({"type": "recovery_in_progress"})
        persona = ctx.profile.get("persona") or (self.repo.get_profile(uid) or {}).get("persona")
        res = invest_advisor(m, ctx.form.get("goals", []), ctx.form.get("risk_comfort", "medium"), persona, recent, a.get("instrument"))
        self._save(run, uid, "invest", a, res)
        return res

    def t_starter_plan(self, uid, a, run):
        ctx = self._ctx(uid)
        res = new_earner_blueprint(compute_metrics(ctx), ctx.form.get("goals", []))
        self._save(run, uid, "blueprint", a, res)
        return res

    def t_plan_life_event(self, uid, a, run):
        from .life.graph import build_life_respond_graph
        out = build_life_respond_graph(self.repo, None).invoke({"user_id": uid, "mode": "declare", "message": a["description"]})
        if out.get("plan_id"):
            run["plan_id"], run["result"] = out["plan_id"], out["result"]
        return out["result"]

    def t_check_scheme(self, uid, a, run):
        from .trust.graph import build_trust_graph
        out = build_trust_graph(self.repo, self.lookup).invoke(
            {"user_id": uid, "query": {"description": a["description"], "url": a.get("url")}})
        run["result"] = out["result"]
        return out["result"]

    def t_get_alerts_goals_plans(self, uid, a, run):
        ctx = self._ctx(uid)
        rv = self.repo.list_reviews(uid)
        return {"open_fraud_alerts": self.repo.list_fraud_alerts(uid, "open")[:10], "events": self.repo.get_events(uid)[-10:],
                "goals": self.repo.list_goals(uid), "monthly_plan": (self.repo.get_active_monthly_plan(uid, plan_month_for(ctx)) or {}).get("plan"),
                "latest_review": rv[-1] if rv else None, "active_plans": [
                    {"id": p["id"], "type": p["type"], "status": p["status"]} for p in self.repo.list_plans(uid, "active")[:8]]}

    def t_knowledge_search(self, uid, a, run):
        if not self.knowledge:
            return {"hits": []}
        return {"hits": [{"title": h["title"], "body": h["body"]} for h in self.knowledge(a["query"][:300], 3)]}

    def t_calculate(self, uid, a, run):
        return {"result": _eval(ast.parse(a["expression"], mode="eval"))}

    def _save(self, run, uid, type_, inputs, res):
        run["plan_id"] = self.repo.add_plan(uid, type_, inputs, res)
        run["result"] = res
