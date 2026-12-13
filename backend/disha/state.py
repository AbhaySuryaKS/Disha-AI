import operator
from typing import Annotated, TypedDict


class AcquisitionState(TypedDict, total=False):
    # ---- inputs ------------------------------------------------------------------
    user_id: str
    form_data: dict              # raw onboarding form (dict from the frontend)
    statement_paths: list[str]   # statement files uploaded with the form
    # ---- working data ------------------------------------------------------------
    new_paths: list[str]         # files waiting to be ingested
    form: dict                   # validated form
    expenses: list[dict]         # [{label, amount_monthly, type, type_source, category}]
    needs_confirmation: list[dict]
    ingest_summary: dict
    gaps: dict
    gap_acknowledged: bool
    gap_rounds: int
    actuals: dict
    comparison: list[dict]
    signals: dict
    persona: dict
    financial_profile: dict
    # ---- outputs -----------------------------------------------------------------
    status: str                  # blocked | invalid | ready
    is_new_earner: bool
    next_agent: str
    result: dict
    # lists that several nodes append to use a reducer so they are merged, not overwritten
    errors: Annotated[list, operator.add]
    warnings: Annotated[list, operator.add]
    messages: Annotated[list, operator.add]
