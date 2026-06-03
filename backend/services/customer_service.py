"""Customer business logic.

Pure logic — no Flask, no LLM. Each function opens its own short-lived
session and returns plain dicts (detached from the ORM) so callers (tools,
routes) never have to manage SQLAlchemy session lifecycles.
"""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from db.database import session_scope
from logging_config import get_logger
from models import Account, Customer, Holding, Interaction, Product

log = get_logger("service.customer")


def _customer_summary(c: Customer, balance: float) -> dict[str, Any]:
    return {
        "id": c.id,
        "name": c.name,
        "segment": c.segment,
        "annual_income": round(c.annual_income, 2),
        "balance": round(balance, 2),
        "tenure_months": c.relationship_tenure_months,
        "credit_score": c.credit_score,
        "city": c.city,
        "risk_profile": c.risk_profile,
    }


def query_customers(
    *,
    segment: Optional[str] = None,
    min_income: Optional[float] = None,
    max_income: Optional[float] = None,
    city: Optional[str] = None,
    min_balance: Optional[float] = None,
    holds_product: Optional[str] = None,
    excludes_product: Optional[str] = None,
    min_credit_score: Optional[int] = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Filter the customer base. Returns compact summaries ordered by balance desc.

    ``holds_product`` / ``excludes_product`` match on product *category*.
    """
    active_filters = {k: v for k, v in dict(
        segment=segment, min_income=min_income, max_income=max_income, city=city,
        min_balance=min_balance, holds_product=holds_product,
        excludes_product=excludes_product, min_credit_score=min_credit_score).items()
        if v is not None}
    log.info(f"Searching the customer database. Conditions: {active_filters or 'none'} "
             f"(returning up to {limit}).")
    with session_scope() as s:
        stmt = select(Customer).options(selectinload(Customer.accounts))
        if segment:
            stmt = stmt.where(Customer.segment == segment)
        if min_income is not None:
            stmt = stmt.where(Customer.annual_income >= min_income)
        if max_income is not None:
            stmt = stmt.where(Customer.annual_income <= max_income)
        if city:
            stmt = stmt.where(Customer.city == city)
        if min_credit_score is not None:
            stmt = stmt.where(Customer.credit_score >= min_credit_score)

        customers = s.execute(stmt).scalars().all()

        # Product holding filters require a category->customer map.
        held_by_cat = _holdings_by_category(s)

        rows: list[tuple[float, dict]] = []
        for c in customers:
            balance = sum(a.balance for a in c.accounts)
            if min_balance is not None and balance < min_balance:
                continue
            if holds_product and c.id not in held_by_cat.get(holds_product, set()):
                continue
            if excludes_product and c.id in held_by_cat.get(excludes_product, set()):
                continue
            rows.append((balance, _customer_summary(c, balance)))

        rows.sort(key=lambda r: r[0], reverse=True)
        final = [r[1] for r in rows[: max(1, limit)]]
        top = final[0]["name"] if final else "—"
        log.info(f"The search matched {len(rows)} customer(s); returning the top {len(final)}. "
                 f"Highest-balance match: {top}.")
        return final


def _holdings_by_category(session) -> dict[str, set[int]]:
    pairs = session.execute(
        select(Product.category, Holding.customer_id)
        .join(Holding, Holding.product_id == Product.id)
        .where(Holding.status == "active")
    ).all()
    out: dict[str, set[int]] = {}
    for cat, cust_id in pairs:
        out.setdefault(cat, set()).add(cust_id)
    return out


def get_customer_360(customer_id: int) -> Optional[dict[str, Any]]:
    """Full detail view for a single customer (used by the dashboard route)."""
    with session_scope() as s:
        c = s.execute(
            select(Customer)
            .options(
                selectinload(Customer.accounts),
                selectinload(Customer.holdings).selectinload(Holding.product),
                selectinload(Customer.interactions),
            )
            .where(Customer.id == customer_id)
        ).scalar_one_or_none()
        if c is None:
            return None
        balance = sum(a.balance for a in c.accounts)
        return {
            **_customer_summary(c, balance),
            "age": c.age,
            "gender": c.gender,
            "occupation": c.occupation,
            "email": c.email,
            "phone": c.phone,
            "accounts": [
                {
                    "id": a.id,
                    "type": a.account_type,
                    "balance": round(a.balance, 2),
                    "avg_balance_3m": round(a.avg_balance_3m, 2),
                }
                for a in c.accounts
            ],
            "holdings": [
                {
                    "product": h.product.name,
                    "category": h.product.category,
                    "status": h.status,
                }
                for h in c.holdings
            ],
            "interactions": [
                {
                    "channel": i.channel,
                    "type": i.type,
                    "notes": i.notes,
                    "outcome": i.outcome,
                    "date": i.date.strftime("%Y-%m-%d"),
                }
                for i in sorted(c.interactions, key=lambda x: x.date, reverse=True)
            ],
        }


def get_customer_record(customer_id: int) -> Optional[dict[str, Any]]:
    """Lightweight raw attributes used internally by scoring/messaging."""
    with session_scope() as s:
        c = s.execute(
            select(Customer).options(
                selectinload(Customer.accounts),
                selectinload(Customer.holdings).selectinload(Holding.product),
                selectinload(Customer.interactions),
            ).where(Customer.id == customer_id)
        ).scalar_one_or_none()
        if c is None:
            return None
        return {
            "id": c.id,
            "name": c.name,
            "age": c.age,
            "gender": c.gender,
            "city": c.city,
            "occupation": c.occupation,
            "annual_income": c.annual_income,
            "segment": c.segment,
            "relationship_tenure_months": c.relationship_tenure_months,
            "credit_score": c.credit_score,
            "risk_profile": c.risk_profile,
            "balance": sum(a.balance for a in c.accounts),
            "avg_balance_3m": sum(a.avg_balance_3m for a in c.accounts),
            "account_ids": [a.id for a in c.accounts],
            "held_categories": [h.product.category for h in c.holdings if h.status == "active"],
            "held_products": [h.product.name for h in c.holdings if h.status == "active"],
            "last_interaction": (
                max((i.date for i in c.interactions), default=None).strftime("%Y-%m-%d")
                if c.interactions else None
            ),
            "interaction_notes": [i.notes for i in sorted(
                c.interactions, key=lambda x: x.date, reverse=True)][:2],
        }
