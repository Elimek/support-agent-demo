"""Pydantic models for the draft-only support API."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

_NAME = re.compile(r"^[A-Za-z][A-Za-z .'\-]{0,60}$")
_BLOCKED_NAME = re.compile(
    r"\b(?:ignore|instruction|instructions|system|prompt|assistant|previous|sudo)\b",
    re.I,
)


class SuggestRequest(BaseModel):
    """A fake customer message plus optional fake ticket context.

    `polish` opts into a tone rewrite when OPENAI_API_KEY is set. The
    deterministic draft is always available, and nothing is sent.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "message": "Where is order BRM-10482?",
                    "customer_name": "Jordan Hale",
                    "ticket_id": "T-2041",
                    "order_id": "BRM-10482",
                    "polish": False,
                }
            ]
        }
    )

    message: str = Field(..., min_length=1, max_length=4000)
    ticket_id: str | None = Field(default=None, max_length=16)
    customer_name: str | None = Field(default=None, max_length=80)
    order_id: str | None = Field(default=None, max_length=16)
    product_sku: str | None = Field(default=None, max_length=32)
    polish: bool = False

    @field_validator("message")
    @classmethod
    def strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message is empty")
        return cleaned

    @field_validator("customer_name", "ticket_id", "order_id", "product_sku")
    @classmethod
    def blank_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class SourceHit(BaseModel):
    source_id: str
    title: str
    snippet: str
    score: float = Field(..., ge=0)


class SuggestResponse(BaseModel):
    classification: str
    disposition: str
    confidence: float = Field(..., ge=0, le=1)
    suggested_reply: str
    sources: list[SourceHit]
    rules: list[str]
    polished: bool
    auto_send: bool = False

    @field_validator("auto_send")
    @classmethod
    def never_send(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError("auto_send is always false")
        return False

    @field_validator("disposition")
    @classmethod
    def known_disposition(cls, value: str) -> str:
        if value not in {"draft", "defer", "refuse"}:
            raise ValueError("unknown disposition")
        return value


def safe_customer_name(value: str | None) -> str | None:
    """Keep a plain personal name. Drop anything that looks like an instruction."""
    if not value:
        return None
    cleaned = " ".join(value.split())
    parts = cleaned.split(" ")
    if not 1 <= len(parts) <= 3:
        return None
    if not _NAME.fullmatch(cleaned) or _BLOCKED_NAME.search(cleaned):
        return None
    return cleaned
