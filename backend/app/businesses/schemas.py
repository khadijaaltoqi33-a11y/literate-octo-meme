import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.money import MoneyError, parse_omr

Category = Literal["sweets_bakery", "home_food", "perfume_incense", "clothing_fashion", "handicrafts", "cafe",
                   "small_store", "agriculture", "services", "other"]
Wilayat = Literal["ibra", "al_mudhaibi", "bidiyah", "al_qabil", "wadi_bani_khalid", "dima_wa_attaiyin", "sinaw", "other"]
RecordingMethod = Literal["paper_notebook", "excel", "phone_notes", "whatsapp", "memory", "app", "none"]
PaymentMethod = Literal["cash", "bank_transfer", "credit"]
MAX_FIXED_EXPENSE_BAISA = 100_000 * 1000


def _no_markup(v: str) -> str:
    if re.search(r"[<>{}]", v):
        raise ValueError("invalid_characters")
    return v


class FixedExpenseIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    label: str = Field(min_length=1, max_length=60)
    monthly_amount: str = Field(description='OMR amount as string, e.g. "150" or "12.500"', max_length=20)

    _label = field_validator("label")(_no_markup)

    @field_validator("monthly_amount")
    @classmethod
    def _amount(cls, v: str) -> str:
        try:
            b = parse_omr(v)
        except MoneyError as e:
            raise ValueError("invalid_amount") from e
        if b <= 0 or b > MAX_FIXED_EXPENSE_BAISA:
            raise ValueError("amount_out_of_range")
        return v

    @property
    def monthly_baisa(self) -> int:
        return parse_omr(self.monthly_amount)


class OnboardingIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120)
    category: Category
    products_description: str = Field(min_length=2, max_length=500)
    wilayat: Wilayat
    recording_method: RecordingMethod
    has_fixed_expenses: bool
    fixed_expenses: list[FixedExpenseIn] = Field(default_factory=list, max_length=10)
    payment_methods: list[PaymentMethod] = Field(min_length=1, max_length=3)
    aggregate_consent: bool = False

    _name = field_validator("name", "products_description")(_no_markup)

    @field_validator("payment_methods")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @model_validator(mode="after")
    def _consistency(self):
        if not self.has_fixed_expenses and self.fixed_expenses:
            raise ValueError("fixed_expenses_given_but_flag_false")
        return self


class FixedExpenseOut(BaseModel):
    label: str
    monthly_baisa: int
    monthly_amount: str


class ProfileOut(BaseModel):
    products_description: str
    recording_method: str
    has_fixed_expenses: bool
    fixed_expenses: list[FixedExpenseOut]
    fixed_expenses_total_baisa: int
    fixed_expenses_total: str
    payment_methods: list[str]
    aggregate_consent: bool


class BusinessOut(BaseModel):
    id: uuid.UUID
    name: str
    category: str
    wilayat: str
    governorate: str
    currency: str
    is_demo: bool
    my_role: str
    onboarding_completed_at: datetime | None
    created_at: datetime
    profile: ProfileOut | None
    logo_version: str | None = None
