"""Monthly plan review: did the user follow last month's plan? (compliment, or say so and fix the plan)."""
from __future__ import annotations

from ..narrator import narrate

import calendar
import math

import pandas as pd

from .. import config
from .context import Context, ceil100, compute_metrics, next_month
from .planners import build_monthly_plan, find_recovery_schedule

NOT_LARGE_CATS = config.FIXED_CATS | {"loan_emi", "investment", "savings_transfer", "rent"}


def month_status(tx: pd.DataFrame, month: str) -> dict:
    per = pd.Period(month, "M")
    in_m = tx[tx["txn_date"].dt.to_period("M") == per]
    if in_m.empty:
        return {"has_data": False, "complete": False}
    days = calendar.monthrange(per.year, per.month)[1]
    last_day = int(in_m["txn_date"].dt.day.max())
    nxt = tx[tx["txn_date"].dt.to_period("M") == per + 1]
    complete = (not nxt.empty) or last_day >= days - 5
    return {"has_data": True, "complete": complete, "last_day": last_day, "days": days}


def _plan_for_review(repo, user_id: str, month: str) -> dict | None:
    plans = repo.get_monthly_plans(user_id, month)
    if not plans:
        return None
    start = f"{month}-01"
    before = [p for p in plans if p["created_at"][:10] <= start]
    return (before[-1] if before else plans[0])


def _large_debits(tx_m: pd.DataFrame, income: float, events: list) -> tuple[list, list]:
    threshold = max(config.LARGE_DEBIT_ABS, config.LARGE_DEBIT_INCOME_SHARE * income)
    unexcused, excused = [], []
    for r in tx_m[(tx_m["debit"] > threshold) & (~tx_m["category"].isin(NOT_LARGE_CATS))].itertuples():
        covered = any(abs(e["amount"] - r.debit) <= 0.2 * r.debit or
                      (e.get("category") == r.category and e["amount"] >= 0.5 * r.debit) for e in events)
        (excused if covered else unexcused).append({"date": r.txn_date.date().isoformat(), "narration": r.narration,
                                                    "amount": float(r.debit), "category": r.category})
    return unexcused, excused


def _status_for(score: float) -> str:
    return "followed" if score >= config.FOLLOWED_MIN else "partial" if score >= config.PARTLY_MIN else "missed"


def review_month(ctx: Context, month: str, persist: bool = True) -> dict:
    repo, uid = ctx.repo, ctx.user_id
    ms = month_status(ctx.tx, month)
    mp = _plan_for_review(repo, uid, month)
    if mp is None:
        return {"status": "no_plan", "month": month, "message": "No plan existed for this month, so there is nothing to review yet."}
    if not ms["has_data"]:
        return {"status": "no_data", "month": month, "message": f"No statement for {month} yet."}
    plan = mp["plan"]
    tx_m = ctx.tx[ctx.tx["txn_date"].dt.to_period("M") == pd.Period(month, "M")]
    actual = tx_m[tx_m["debit"] > 0].groupby("category")["debit"].sum().to_dict()
    events = repo.get_events(uid, month)
    excused = {}
    for e in events:
        if e.get("category"):
            excused[e["category"]] = excused.get(e["category"], 0.0) + e["amount"]

    items = []
    for cat, limit in plan["limits"].items():
        a = float(actual.get(cat, 0.0))
        eff = max(0.0, a - excused.get(cat, 0.0))
        items.append({"category": cat, "planned": limit, "actual": round(a, 2), "excused": round(min(a, excused.get(cat, 0.0)), 2),
                      "difference": round(eff - limit, 2), "score": round(min(1.0, limit / eff), 3) if eff > 0 else 1.0,
                      "ok": eff <= limit})

    if not ms["complete"]:                                              # statement ends mid-month: interim check only
        pct = ms["last_day"] / ms["days"]
        return {"status": "interim", "month": month, "month_progress": round(pct, 2), "items": items,
                "message": "The statement covers only part of the month, so this is a progress check. " +
                           "; ".join(f"{i['category'].replace('_', ' ')}: {i['actual'] / i['planned']:.0%} of the limit used"
                                     for i in items if i["planned"])}

    flex_score = sum(i["score"] for i in items) / len(items) if items else 1.0
    planned_transfer = plan["savings_target"] + plan["recovery_target"]
    actual_transfer = float(actual.get("savings_transfer", 0.0)) + max(0.0, float(actual.get("investment", 0.0)) - plan["sip_target"])
    transfer_score = min(1.0, actual_transfer / planned_transfer) if planned_transfer > 0 else 1.0
    unexcused, excused_large = _large_debits(tx_m, plan["income_expected"], events)
    discipline = 0.0 if unexcused else 1.0
    score = round(100 * (config.W_FLEX * flex_score + config.W_TRANSFER * transfer_score + config.W_DISCIPLINE * discipline), 1)
    status = _status_for(score)

    prior = [r for r in repo.list_reviews(uid) if r["month"] < month]
    streak = 0
    if status == "followed":
        streak = 1
        for r in reversed(prior):
            if r["status"] == "followed":
                streak += 1
            else:
                break
    consecutive_missed = 0
    if status == "missed":
        consecutive_missed = 1
        for r in reversed(prior):
            if r["status"] == "missed":
                consecutive_missed += 1
            else:
                break

    # update the active recovery plan (if any) with what was actually transferred
    recovery_info = None
    rp = repo.get_latest_plan(uid, "recovery", "active")
    if rp and plan["recovery_target"] > 0:
        paid = min(actual_transfer, plan["recovery_target"])
        res = rp["result"]
        res["remaining"] = round(max(0.0, res.get("remaining", res.get("uncovered", 0.0)) - paid), 2)
        repo.update_plan(rp["id"], res, "completed" if res["remaining"] <= 0 else None)
        recovery_info = {"remaining": res["remaining"], "paid_this_month": round(paid, 2), "completed": res["remaining"] <= 0}

    review = {"status": status, "month": month, "score": score, "plan_id": mp["id"], "plan_version": plan["version"],
              "items": items, "flex_score": round(flex_score, 3), "transfer_score": round(transfer_score, 3),
              "discipline": discipline, "planned_transfer": planned_transfer, "actual_transfer": round(actual_transfer, 2),
              "excused_events": [{"type": e["type"], "amount": e["amount"], "category": e.get("category")} for e in events],
              "large_unplanned": unexcused, "large_excused": excused_large, "streak": streak, "recovery": recovery_info}

    options = None
    if status == "missed":
        m = compute_metrics(ctx)
        remaining = recovery_info["remaining"] if recovery_info else 0.0
        shortfall = max(0.0, planned_transfer - actual_transfer)
        over = [i["category"] for i in items if not i["ok"]]
        options = replan_after_miss(m, shortfall, remaining, next_month(month), consecutive_missed, over)
        review["consecutive_missed"] = consecutive_missed
    review["options"] = options
    review["message"] = narrate(repo, uid, "review", {k: review[k] for k in review if k != "options"},
                                "Tell the person how last month went against their plan: lead with the honest verdict, name the categories that slipped "
                                "and the amount saved versus planned, and what happens next. If they followed the plan, say what specifically they did right.",
                                review_message(review), max_words=70)
    if persist:
        review["id"] = repo.save_review(uid, month, mp["id"], score, status, review, review["message"], options, streak)
    return review


# ----------------------------------------------------------------------------------------------
def replan_after_miss(m: dict, shortfall: float, remaining_recovery: float, start_month: str,
                      consecutive_missed: int, over_cats: list) -> dict:
    catch_up = remaining_recovery if remaining_recovery > 0 else shortfall
    if consecutive_missed >= config.REALISTIC_AFTER_MISSES:
        plan = build_monthly_plan(m, start_month, cut_pct=1 - config.REALISTIC_LIMIT_FACTOR, savings_factor=0.5)
        return {"realistic": {"label": "Realistic plan", "cut_pct": 1 - config.REALISTIC_LIMIT_FACTOR, "months": None,
                              "monthly_recovery": 0.0, "plan": plan,
                              "note": "Limits are set close to what you really spend, with a smaller savings target and "
                                      "an automatic transfer on salary day."}}
    if catch_up <= 0:
        limits = {c: ceil100(v * (0.85 if c in over_cats else 1.0)) for c, v in m["flex_by_cat"].items() if v > 0}
        return {"gentler": {"label": "Gentler plan", "cut_pct": 0.15, "months": None, "monthly_recovery": 0.0,
                            "plan": build_monthly_plan(m, start_month, limits=limits)}}
    gentle = find_recovery_schedule(catch_up, m, config.RECOVERY_CUTS, config.RECOVERY_MAX_MONTHS)
    fallback = {"cut_pct": max(config.RECOVERY_CUTS), "months": config.RECOVERY_MAX_MONTHS, "sip_paused": False}
    gentle = gentle or fallback
    if remaining_recovery <= 0:                                  # plain savings shortfall: spread over a few months
        gentle = {**gentle, "months": max(gentle["months"], config.CATCH_UP_MONTHS)}
    cap_fast = (m["free_cash_flow"] + m["flexible_avg"] * max(config.RECOVERY_CUTS)) * config.RECOVERY_CAPACITY_USE
    n_fast = max(1, math.ceil(catch_up / cap_fast)) if cap_fast > 0 else gentle["months"]
    opts = {"gentler": {"label": "Gentler plan", **gentle}}
    if n_fast < gentle["months"]:
        opts["stricter"] = {"label": "Stricter plan", "cut_pct": max(config.RECOVERY_CUTS), "months": n_fast, "sip_paused": False}
    for o in opts.values():
        o["monthly_recovery"] = ceil100(catch_up / o["months"])
        o["catch_up_total"] = round(catch_up, 2)
        o["plan"] = build_monthly_plan(m, start_month, recovery_target=o["monthly_recovery"], cut_pct=o["cut_pct"],
                                       sip_target=0.0 if o.get("sip_paused") else None)
    return opts


# ----------------------------------------------------------------------------------------------
def review_message(r: dict) -> str:
    over = sorted([i for i in r["items"] if not i["ok"]], key=lambda i: -i["difference"])
    name = lambda i: i["category"].replace("_", " ")
    if r["status"] == "followed":
        s = (f"Well done! You stayed within your limits and moved ₹{r['actual_transfer']:,.0f} of the planned "
             f"₹{r['planned_transfer']:,.0f}. Your score is {r['score']:.0f}.")
        if r["streak"] > 1:
            s += f" That is {r['streak']} months in a row."
        if r.get("recovery") and r["recovery"]["completed"]:
            s += " Your emergency recovery is complete."
        return s
    bits = [f"{name(i)} was ₹{i['actual'] - i['excused']:,.0f} against a ₹{i['planned']:,.0f} limit" for i in over[:2]]
    short = max(0.0, r["planned_transfer"] - r["actual_transfer"])
    if short > 0:
        bits.append(f"only ₹{r['actual_transfer']:,.0f} of the planned ₹{r['planned_transfer']:,.0f} was saved")
    if r["large_unplanned"]:
        bits.append(f"a large unplanned expense of ₹{r['large_unplanned'][0]['amount']:,.0f} was not in the plan")
    detail = "; ".join(bits)
    if r["status"] == "partial":
        return f"You mostly followed the plan (score {r['score']:.0f}). The slips: {detail}. Small adjustment made."
    return (f"You didn't follow last month's plan (score {r['score']:.0f}): {detail}. "
            "Here is a corrected plan for the coming months.")
