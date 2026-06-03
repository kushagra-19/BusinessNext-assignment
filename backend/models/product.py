"""Product entity — the bank's catalog with eligibility rules."""
from __future__ import annotations

from typing import Any, List

from sqlalchemy import Float, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models import Base


class Product(Base):
    __tablename__ = "products"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    # Personal Loan, Credit Card, Fixed Deposit, Mutual Fund, Home Loan, Insurance
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    min_income: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    min_credit_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    base_interest_rate: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    description: Mapped[str] = mapped_column(String(240), nullable=False)
    # Free-form structured rules, e.g. {"min_tenure_months": 6, "max_age": 60}
    eligibility_rules: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    holdings: Mapped[List["Holding"]] = relationship(back_populates="product")
