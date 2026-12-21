from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .services import normalize_bd_phone


def _phone(v: str) -> str:
    normalized = normalize_bd_phone(v)
    if not normalized:
        raise ValueError("phone must be a valid Bangladeshi mobile number, e.g. 01712345678")
    return normalized


class LeadCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    phone: str
    email: str | None = Field(default=None, max_length=200)
    message: str = Field(min_length=1, max_length=4000)
    source: str = Field(default="api", max_length=60)
    is_demo: bool = False

    _check_phone = field_validator("phone")(_phone)

    @field_validator("email")
    @classmethod
    def _check_email(cls, v):
        if v is not None and "@" not in v:
            raise ValueError("email must contain @")
        return v


class LeadStatusPatch(BaseModel):
    status: Literal["new", "contacted", "qualified", "converted", "lost"]


class OrderItem(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    qty: int = Field(ge=1, le=1000)
    unit_price: float = Field(ge=0)


class OrderCreate(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    phone: str
    address: str = Field(default="", max_length=1000)
    items: list[OrderItem] = Field(min_length=1)
    source: str = Field(default="api", max_length=60)
    is_demo: bool = False

    _check_phone = field_validator("phone")(_phone)


class FollowUpCreate(BaseModel):
    lead_id: int
    due_at: datetime
    channel: Literal["phone", "email", "telegram", "whatsapp"] = "phone"
    message: str = Field(min_length=1, max_length=2000)
