import re
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

DEMO_EMAIL_DOMAIN = "demo.dafter.example"
_OM_PHONE = re.compile(r"^(?:\+?968)?([79]\d{7})$")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def normalize_phone(raw: str) -> str:
    s = re.sub(r"[\s\-()]", "", raw.translate(_DIGITS))
    if s.startswith("00"):
        s = "+" + s[2:]
    m = _OM_PHONE.match(s)
    if not m:
        raise ValueError("invalid_omani_phone")
    return "+968" + m.group(1)


class RegisterIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=20)
    password: str = Field(min_length=1, max_length=256)
    locale: Literal["ar", "en"] = "ar"
    accept_terms: Literal[True]
    accept_privacy: Literal[True]

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v else None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str | None) -> str | None:
        if v and v.lower().endswith("@" + DEMO_EMAIL_DOMAIN):
            raise ValueError("reserved_demo_domain")
        return v.lower() if v else None

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        if re.search(r"[<>{}]", v):
            raise ValueError("invalid_characters")
        return v

    @model_validator(mode="after")
    def _identifier(self):
        if not self.email and not self.phone:
            raise ValueError("email_or_phone_required")
        return self


class LoginIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    identifier: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class MembershipOut(BaseModel):
    business_id: uuid.UUID
    name: str
    member_role: str
    onboarding_completed: bool
    is_demo: bool


class UserOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    role: str
    locale: str
    is_demo: bool
    businesses: list[MembershipOut] = []


class LocaleIn(BaseModel):
    locale: Literal["ar", "en"]
