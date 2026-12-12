"""Pydantic request/response schemas with validation."""
import datetime as dt
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, PlainSerializer, field_validator

from .security import validate_password_strength

Money = Annotated[Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")]
Amount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
CURRENCIES = {"INR", "USD", "EUR", "GBP", "JPY", "AUD", "CAD", "AED", "SGD"}


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Auth / user ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("password")
    @classmethod
    def _pw(cls, v):
        return validate_password_strength(v)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(ORM):
    id: int
    email: EmailStr
    full_name: str
    currency: str
    theme: str
    created_at: datetime


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    currency: str | None = None
    theme: Literal["light", "dark"] | None = None

    @field_validator("currency")
    @classmethod
    def _cur(cls, v):
        if v is not None and v.upper() not in CURRENCIES:
            raise ValueError(f"Currency must be one of {sorted(CURRENCIES)}")
        return v.upper() if v else v


class PasswordChange(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def _pw(cls, v):
        return validate_password_strength(v)


# ---------- Categories ----------
class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: Literal["expense", "income"] = "expense"
    color: str = Field(default="#6366f1", pattern=r"^#[0-9a-fA-F]{6}$")


class CategoryOut(ORM):
    id: int
    name: str
    kind: str
    color: str


# ---------- Income ----------
class IncomeIn(BaseModel):
    source: str = Field(min_length=1, max_length=120)
    amount: Amount
    date: dt.date
    description: str | None = Field(default=None, max_length=255)


class IncomeUpdate(BaseModel):
    source: str | None = Field(default=None, min_length=1, max_length=120)
    amount: Amount | None = None
    date: dt.date | None = None
    description: str | None = Field(default=None, max_length=255)


class IncomeOut(ORM):
    id: int
    source: str
    amount: Money
    date: dt.date
    description: str | None


# ---------- Expense ----------
class ExpenseIn(BaseModel):
    category_id: int | None = None
    amount: Amount
    date: dt.date
    description: str = Field(min_length=1, max_length=255)
    payment_method: str | None = Field(default=None, max_length=30)


class ExpenseUpdate(BaseModel):
    category_id: int | None = None
    amount: Amount | None = None
    date: dt.date | None = None
    description: str | None = Field(default=None, min_length=1, max_length=255)
    payment_method: str | None = Field(default=None, max_length=30)


class ExpenseOut(ORM):
    id: int
    category_id: int | None
    category_name: str | None = None
    amount: Money
    date: dt.date
    description: str
    payment_method: str | None


class Page(BaseModel):
    items: list
    total: int
    page: int
    page_size: int
    pages: int
    total_amount: float = 0.0


# ---------- Budgets ----------
class BudgetIn(BaseModel):
    year: int = Field(ge=2000, le=2100)
    month: int = Field(ge=1, le=12)
    category_id: int | None = None
    amount: Amount
    alert_threshold: int = Field(default=80, ge=1, le=100)


class BudgetUpdate(BaseModel):
    amount: Amount | None = None
    alert_threshold: int | None = Field(default=None, ge=1, le=100)


class BudgetOut(ORM):
    id: int
    year: int
    month: int
    category_id: int | None
    category_name: str | None = None
    amount: Money
    alert_threshold: int
    spent: float = 0.0
    remaining: float = 0.0
    percent_used: float = 0.0
    status: str = "ok"


# ---------- Notifications ----------
class NotificationOut(ORM):
    id: int
    level: str
    title: str
    message: str
    is_read: bool
    created_at: datetime


# ---------- AI ----------
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None


class MessageOut(ORM):
    id: int
    role: str
    content: str
    meta: dict | None = None
    created_at: datetime


class ChatOut(BaseModel):
    conversation_id: int
    reply: MessageOut


class ConversationOut(ORM):
    id: int
    title: str
    created_at: datetime
