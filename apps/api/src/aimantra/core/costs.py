"""The cost ledger (docs/03 §5, §10): one append-only `cost_entries` row per AI call, in ₹ at the
configured exchange rate, with who or what caused it. Plus the monthly cap: paid calls stop when this
month's spend reaches `team_settings.monthly_cap_inr` (the 80 % warning arrives in F13)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml
from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Uuid, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from aimantra.core.config import get_settings
from aimantra.core.db import Base, Timestamped, utcnow
from aimantra.core.errors import AppError

LLM_CONFIG = Path(__file__).resolve().parents[3] / "config" / "llm.yaml"
IST = ZoneInfo("Asia/Kolkata")
DEFAULT_CAP_INR = 2000


class CostEntry(Timestamped, Base):
    __tablename__ = "cost_entries"
    __table_args__ = (Index("ix_cost_entries_subject", "subject_type", "subject_id"),)

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    task: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    units: Mapped[int] = mapped_column(Integer, nullable=False)  # tokens, all kinds together
    unit_kind: Mapped[str] = mapped_column(String(16), nullable=False, default="tokens")
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    web_searches: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")  # F5
    usd_amount: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False)
    fx_rate: Mapped[Decimal] = mapped_column(Numeric(8, 2), nullable=False)
    cost_inr: Mapped[Decimal] = mapped_column(Numeric(12, 4), nullable=False)
    ok: Mapped[bool] = mapped_column(
        nullable=False, default=True
    )  # false: refused or unusable (still billed)
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"), index=True)
    content_item_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("content_items.id"), index=True
    )
    subject_type: Mapped[str | None] = mapped_column(String(32))  # e.g. story, topic_prompt
    subject_id: Mapped[str | None] = mapped_column(String(64))
    job_id: Mapped[str | None] = mapped_column(String(64))


@lru_cache
def llm_config() -> dict[str, Any]:
    return yaml.safe_load(LLM_CONFIG.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def price_usd(
    model: str, *, input_tokens: int, output_tokens: int, cache_write: int, cache_read: int
) -> Decimal:
    """US$ for one call. Unknown models (e.g. local ones) cost 0."""
    p = llm_config()["prices_usd_per_mtok"].get(model)
    if not p:
        return Decimal(0)
    total = (
        input_tokens * p["input"]
        + output_tokens * p["output"]
        + cache_write * p["cache_write"]
        + cache_read * p["cache_read"]
    )
    return (Decimal(str(total)) / Decimal(1_000_000)).quantize(Decimal("0.000001"))


def record(
    db: Session,
    *,
    provider: str,
    model: str,
    task: str,
    prompt_version: str,
    input_tokens: int,
    output_tokens: int,
    cache_write_tokens: int = 0,
    cache_read_tokens: int = 0,
    web_searches: int = 0,
    ok: bool = True,
    user_id: uuid.UUID | None = None,
    content_item_id: uuid.UUID | None = None,
    subject_type: str | None = None,
    subject_id: object | None = None,
    job_id: str | None = None,
    units: int | None = None,
    unit_kind: str = "tokens",
    usd_amount: Decimal | None = None,
) -> CostEntry:
    """`units`/`unit_kind`/`usd_amount` are for calls not priced by tokens, e.g. a voice billed per
    character (F8); LLM calls leave them out and are priced from config/llm.yaml."""
    fx = Decimal(str(get_settings().usd_inr_rate))
    usd = (
        usd_amount
        if usd_amount is not None
        else (
            price_usd(
                model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cache_write=cache_write_tokens,
                cache_read=cache_read_tokens,
            )
            + Decimal(str(llm_config().get("web_search_usd_per_request", 0))) * web_searches
            if provider == "claude"
            else Decimal(0)
        )
    )
    entry = CostEntry(
        provider=provider,
        model=model,
        task=task,
        prompt_version=prompt_version,
        units=units
        if units is not None
        else input_tokens + output_tokens + cache_write_tokens + cache_read_tokens,
        unit_kind=unit_kind,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_write_tokens=cache_write_tokens,
        cache_read_tokens=cache_read_tokens,
        web_searches=web_searches,
        usd_amount=usd,
        fx_rate=fx,
        cost_inr=(usd * fx).quantize(Decimal("0.0001")),
        ok=ok,
        user_id=user_id,
        content_item_id=content_item_id,
        subject_type=subject_type,
        subject_id=str(subject_id) if subject_id is not None else None,
        job_id=job_id,
    )
    db.add(entry)
    return entry


def month_start(now: datetime | None = None) -> datetime:
    """Start of this calendar month in India, as a UTC instant."""
    local = (now or utcnow()).astimezone(IST)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(UTC)


def month_spend_inr(db: Session, now: datetime | None = None) -> Decimal:
    q = select(func.coalesce(func.sum(CostEntry.cost_inr), 0)).where(
        CostEntry.occurred_at >= month_start(now)
    )
    return Decimal(str(db.scalar(q)))


def monthly_cap_inr(db: Session) -> int:
    from aimantra.identity.models import TeamSettings

    cap = db.scalar(select(TeamSettings.monthly_cap_inr).limit(1))
    return DEFAULT_CAP_INR if cap is None else int(cap)


class BudgetExceeded(AppError):
    def __init__(self, spent: Decimal, cap: int):
        super().__init__(
            402,
            "budget",
            f"This month's AI spend (₹{spent:.2f}) has reached the cap of ₹{cap}. "
            "The Owner can raise it in Settings → Team.",
        )


def check_budget(db: Session) -> None:
    """Raise BudgetExceeded when this month's paid spend has reached the cap."""
    spent, cap = month_spend_inr(db), monthly_cap_inr(db)
    if spent >= cap:
        raise BudgetExceeded(spent, cap)
