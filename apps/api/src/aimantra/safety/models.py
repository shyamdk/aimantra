"""`safety_checks`: one row per check, with the policy version it was judged under."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from aimantra.core.db import Base, Timestamped


class SafetyCheck(Timestamped, Base):
    __tablename__ = "safety_checks"

    subject_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    policy_version: Mapped[str] = mapped_column(String(16), nullable=False)
    provider: Mapped[str] = mapped_column(
        String(64), nullable=False
    )  # "rules", "claude:claude-haiku-5-5", "none"
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="")  # the deciding category
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    decision: Mapped[str] = mapped_column(String(16), nullable=False)  # pass / review / block
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="")
    details: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
