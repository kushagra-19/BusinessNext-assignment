"""Customer entity — the core CRM record an RM works with."""
from __future__ import annotations

from datetime import datetime
from typing import List

from sqlalchemy import DateTime, Float, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models import Base


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    gender: Mapped[str] = mapped_column(String(16), nullable=False)
    city: Mapped[str] = mapped_column(String(64), nullable=False)
    occupation: Mapped[str] = mapped_column(String(64), nullable=False)
    annual_income: Mapped[float] = mapped_column(Float, nullable=False)
    # Mass / Affluent / HNI
    segment: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    relationship_tenure_months: Mapped[int] = mapped_column(Integer, nullable=False)
    credit_score: Mapped[int] = mapped_column(Integer, nullable=False)
    # Conservative / Moderate / Aggressive
    risk_profile: Mapped[str] = mapped_column(String(16), nullable=False)
    email: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    # Hidden label — used ONLY to train the optional ML model. Never read by
    # the heuristic scorer or surfaced to the agent.
    converted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    accounts: Mapped[List["Account"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
    holdings: Mapped[List["Holding"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )
    interactions: Mapped[List["Interaction"]] = relationship(
        back_populates="customer", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"<Customer #{self.id} {self.name} ({self.segment})>"
