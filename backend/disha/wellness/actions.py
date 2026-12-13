"""What happens when the user approves something: plans become the next monthly plan (new version)."""
from __future__ import annotations

from datetime import date

from ..db import Repo
from .context import compute_metrics, load_context
from .planners import build_monthly_plan


def _accepted(repo: Repo, plan_id: int, res: dict, ids: dict, status: str = "accepted") -> None:
    repo.update_plan(plan_id, {**res, "applied_ids": ids}, status)


def apply_plan(repo: Repo, plan_id: int, option: str | None = None) -> dict:
    row = repo.get_plan(plan_id)
    if not row:
        raise KeyError("plan not found")
    uid, res = row["user_id"], row["result"]
    if row["type"] == "hike" and res.get("decision") == "plan":
        proposal = res["monthly_plan_proposal"]
        mid = repo.add_monthly_plan(uid, proposal["month"], proposal, source="hike")
        _accepted(repo, plan_id, res, {"monthly_plan": mid})
        repo.audit(uid, "wellness", "hike_plan_accepted", {"plan_id": plan_id})
        return {"accepted": True, "type": "hike", "month": proposal["month"]}
    if row["type"] == "recovery" and res.get("decision") == "plan":
        option = option or res.get("recommended", "gentle")
        if option not in res["options"]:
            raise ValueError(f"option must be one of {list(res['options'])}")
        opt = res["options"][option]
        ctx = load_context(repo, uid)
        m = compute_metrics(ctx)
        plan = build_monthly_plan(m, res["start_month"], recovery_target=opt["monthly_recovery"], cut_pct=opt["cut_pct"],
                                  sip_target=0.0 if opt["sip_paused"] else None)
        mid = repo.add_monthly_plan(uid, res["start_month"], plan, source=f"recovery_{option}")
        res["applied_ids"] = {"monthly_plan": mid}
        old = repo.get_latest_plan(uid, "recovery", "active")
        if old:
            repo.update_plan(old["id"], status="superseded")
        res.update({"remaining": res["uncovered"], "accepted_option": {k: opt[k] for k in ("monthly_recovery", "cut_pct", "sip_paused", "months")}})
        repo.update_plan(plan_id, res, "active")
        repo.audit(uid, "wellness", "recovery_plan_accepted", {"plan_id": plan_id, "option": option})
        return {"accepted": True, "type": "recovery", "option": option, "month": res["start_month"], "plan": plan}
    if row["type"] in ("job_loss", "income_drop") and res.get("monthly_plan_proposal"):
        proposal = res["monthly_plan_proposal"]
        mid = repo.add_monthly_plan(uid, proposal["month"], proposal, source=row["type"])
        _accepted(repo, plan_id, res, {"monthly_plan": mid})
        repo.audit(uid, "life", f"{row['type']}_plan_accepted", {"plan_id": plan_id})
        return {"accepted": True, "type": row["type"], "month": proposal["month"]}
    if row["type"] == "life_plan":
        ch, proposal, applied = res["changes"], res["monthly_plan_proposal"], []
        ids = {"monthly_plan": repo.add_monthly_plan(uid, proposal["month"], proposal, source="life_plan")}
        applied.append("monthly budget and savings target")
        if ch.get("goal"):
            ids["goal"] = repo.add_goal(uid, ch["goal"]["name"], ch["goal"]["target"], ch["goal"].get("deadline"))
            applied.append("goal")
        if ch.get("monthly_cost"):
            repo.add_adjustment(uid, {"kind": "monthly_cost", "label": ch["monthly_cost"]["label"], "amount": ch["monthly_cost"]["amount"],
                                      "from_month": proposal["month"], "plan_id": plan_id})
            ids["adjustment"] = True
            applied.append("new monthly cost")
        if ch.get("salary"):
            ids["prev_salary"] = (repo.get_form(uid) or {}).get("monthly_salary")
            repo.update_salary(uid, ch["salary"], date.today().isoformat(), "life_plan")
            applied.append("income")
        _accepted(repo, plan_id, res, ids)
        repo.audit(uid, "life", "life_plan_accepted", {"plan_id": plan_id, "title": res["title"], "applied": applied})
        return {"accepted": True, "type": "life_plan", "applied": applied, "month": proposal["month"]}
    if row["type"] == "goal_event":
        n = res["numbers"]
        gid = repo.add_goal(uid, res["name"], n["target"], None)
        _accepted(repo, plan_id, res, {"goal": gid})
        repo.audit(uid, "life", "goal_created", {"plan_id": plan_id, "goal_id": gid})
        return {"accepted": True, "type": "goal_event", "goal_id": gid}
    repo.update_plan(plan_id, status="accepted")                      # invest / purchase / blueprint: tracked as accepted
    repo.audit(uid, "wellness", f"{row['type']}_accepted", {"plan_id": plan_id})
    return {"accepted": True, "type": row["type"]}


def cancel_plan(repo: Repo, plan_id: int, mode: str) -> dict:
    """mode 'stop': nothing applies from now on, what already happened in past months stays.
    mode 'revert': also undoes what the plan changed for past months (monthly plan, income)."""
    row = repo.get_plan(plan_id)
    if not row:
        raise KeyError("plan not found")
    if mode not in ("stop", "revert"):
        raise ValueError("mode must be stop or revert")
    if row["status"] not in ("accepted", "active"):
        raise ValueError(f"Only an approved plan can be cancelled. This one is {row['status']}.")
    uid, res = row["user_id"], row["result"]
    ids, undone = res.get("applied_ids", {}), []
    if ids.get("goal"):
        repo.update_goal(ids["goal"], status="cancelled")
        undone.append("goal")
    if ids.get("adjustment"):
        repo.end_adjustments(uid, plan_id, remove=mode == "revert")
        undone.append("monthly cost")
    this_month = date.today().strftime("%Y-%m")
    mid = ids.get("monthly_plan")
    if mid and (mode == "revert" or (res.get("monthly_plan_proposal") or {}).get("month", "0") >= this_month):
        repo.retire_monthly_plan(mid)
        undone.append("monthly plan")
    if mode == "revert" and ids.get("prev_salary") is not None:
        repo.update_salary(uid, ids["prev_salary"], date.today().isoformat(), "revert")
        undone.append("income")
    repo.update_plan(plan_id, {**res, "cancelled": {"mode": mode, "on": date.today().isoformat(), "undone": undone}}, "cancelled")
    repo.audit(uid, "wellness", f"{row['type']}_cancelled", {"plan_id": plan_id, "mode": mode, "undone": undone})
    return {"cancelled": True, "mode": mode, "undone": undone}


def apply_review_option(repo: Repo, review_id: int, option: str) -> dict:
    rv = repo.get_review_by_id(review_id)
    if not rv or not rv.get("options"):
        raise KeyError("review or options not found")
    if option not in rv["options"]:
        raise ValueError(f"option must be one of {list(rv['options'])}")
    opt = rv["options"][option]
    plan = opt["plan"]
    repo.add_monthly_plan(rv["user_id"], plan["month"], plan, source=f"replan_{option}")
    repo.set_review_option(review_id, option)
    rp = repo.get_latest_plan(rv["user_id"], "recovery", "active")
    if rp and opt.get("monthly_recovery"):
        res = rp["result"]
        res["accepted_option"] = {"monthly_recovery": opt["monthly_recovery"], "cut_pct": opt["cut_pct"],
                                  "sip_paused": bool(opt.get("sip_paused")), "months": opt.get("months")}
        repo.update_plan(rp["id"], res)
    repo.audit(rv["user_id"], "wellness", "replan_option_accepted", {"review_id": review_id, "option": option})
    return {"accepted": True, "option": option, "month": plan["month"], "plan": plan}
