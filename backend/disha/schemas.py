"""Pydantic models for the onboarding form (validated before anything is stored)."""
from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, model_validator


class ExpenseItem(BaseModel):
    label: str = Field(min_length=1)                 # e.g. "outside food"
    amount_monthly: float = Field(ge=0)              # e.g. 3000
    type: Optional[Literal["fixed", "flexible"]] = None   # None -> the agent classifies it


class Investment(BaseModel):
    instrument: Literal["sip", "mutual_fund", "stocks", "fd", "rd", "ppf", "nps", "gold", "other"]
    platform: str = ""
    amount_monthly: float = Field(default=0, ge=0)
    current_value: Optional[float] = Field(default=None, ge=0)
    started_on: Optional[str] = None                 # YYYY-MM
    principal: Optional[float] = Field(default=None, ge=0)
    interest_rate: Optional[float] = Field(default=None, ge=0, le=100)
    tenure_months: Optional[int] = Field(default=None, ge=0)


class EmergencyFund(BaseModel):
    has_fund: bool = False
    amount: float = Field(default=0, ge=0)
    held_in: str = ""                                # savings / fd / liquid fund
    started_on: Optional[str] = None
    per_month: Optional[float] = Field(default=None, ge=0)   # saved every month since started_on; the total is worked out

    @model_validator(mode="after")
    def _amount_needs_fund(self):
        if self.has_fund and self.amount <= 0 and not (self.per_month or 0) > 0:
            raise ValueError("emergency fund amount is required when has_fund is true")
        return self


class InsurancePolicy(BaseModel):
    type: Literal["health", "term_life", "vehicle", "parents_health", "home", "other"]
    cover_amount: Optional[float] = Field(default=None, ge=0)
    premium: float = Field(ge=0)
    frequency: Literal["monthly", "quarterly", "yearly"] = "yearly"
    paid_via: Literal["salary_deduction", "self", "both"]
    count: int = Field(default=1, ge=1)              # how many policies of this type
    started_on: Optional[str] = None
    term_years: Optional[int] = Field(default=None, ge=0)

    @property
    def monthly_premium(self) -> float:
        return self.premium / {"monthly": 1, "quarterly": 3, "yearly": 12}[self.frequency]


class Loan(BaseModel):
    type: str
    emi: float = Field(ge=0)
    outstanding: float = Field(default=0, ge=0)
    interest_rate: Optional[float] = Field(default=None, ge=0, le=100)
    months_left: Optional[int] = Field(default=None, ge=0)
    kind: Literal["loan", "emi"] = "loan"            # loan: interest on the balance left. emi: flat simple interest on the full amount
    principal: Optional[float] = Field(default=None, ge=0)
    tenure_months: Optional[int] = Field(default=None, ge=0)
    started_on: Optional[str] = None
    instalments_paid: Optional[int] = Field(default=None, ge=0)
    confirmed: bool = False


class Goal(BaseModel):
    name: str
    target_amount: float = Field(gt=0)
    deadline: Optional[date] = None


class OnboardingForm(BaseModel):
    user_id: str
    name: str
    city: str
    employment_type: Literal["salaried", "business", "freelance", "student"] = "salaried"
    earning_start_date: Optional[date] = None
    supports_family: bool = False
    dependants: int = Field(default=0, ge=0)
    no_insurance: bool = False
    risk_comfort: Literal["low", "medium", "high"] = "medium"

    monthly_salary: float = Field(gt=0)              # in-hand
    expenses: list[ExpenseItem] = Field(default_factory=list)

    invests: bool = False
    investments: list[Investment] = Field(default_factory=list)
    emergency_fund: EmergencyFund = Field(default_factory=EmergencyFund)
    insurance: list[InsurancePolicy] = Field(default_factory=list)
    loans: list[Loan] = Field(default_factory=list)
    goals: list[Goal] = Field(default_factory=list)

    @model_validator(mode="after")
    def _investments_consistent(self):
        if self.invests and not self.investments:
            raise ValueError("invests is true but no investments were listed (instrument, platform, amount)")
        return self
