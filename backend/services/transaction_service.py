"""Transaction retrieval + behavioral aggregation.

The aggregates here are the *features* the heuristic scorer reads: salary
trend, EMI-to-income load, idle-balance flag, category mix. Computing them in
one place keeps scoring explainable and consistent.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Optional

from sqlalchemy import select

from db.database import session_scope
from logging_config import get_logger
from models import Account, Customer, Transaction

log = get_logger("service.transaction")

_NOW = datetime(2026, 6, 1)  # dataset "today"; keeps demo deterministic


def get_transactions(
    customer_id: int,
    *,
    months: int = 6,
    category: Optional[str] = None,
    include_list: bool = True,
) -> dict[str, Any]:
    """Return recent transactions + computed aggregates for a customer."""
    cutoff = _NOW - timedelta(days=30 * max(1, months))
    log.info(f"Reviewing customer #{customer_id}'s last {months} months of transactions"
             + (f" (only '{category}')" if category else "") + ".")
    with session_scope() as s:
        acct_ids = s.execute(
            select(Account.id).where(Account.customer_id == customer_id)
        ).scalars().all()
        if not acct_ids:
            log.warning(f"Customer #{customer_id} has no bank accounts on record.")
            return {"customer_id": customer_id, "error": "no accounts found", "aggregates": {}}

        cust = s.get(Customer, customer_id)
        avg_balance = s.execute(
            select(Account.avg_balance_3m).where(Account.customer_id == customer_id)
        ).scalars().all()
        total_avg_balance = float(sum(avg_balance))

        stmt = (
            select(Transaction)
            .where(Transaction.account_id.in_(acct_ids))
            .where(Transaction.date >= cutoff)
        )
        if category:
            stmt = stmt.where(Transaction.category == category)
        txns = s.execute(stmt.order_by(Transaction.date.desc())).scalars().all()

        aggregates = _aggregate(txns, cust, total_avg_balance, months)
        log.info(
            f"Customer #{customer_id}: looked at {len(txns)} transactions. "
            f"Income trend {aggregates['salary_trend_pct']}%, "
            f"loan-payment burden {int(aggregates['emi_to_income_ratio']*100)}% of income, "
            f"signs of wanting a loan: {'yes' if aggregates['loan_intent_signal'] else 'no'}, "
            f"large unused balance: {'yes' if aggregates['idle_balance_flag'] else 'no'}."
        )

        result: dict[str, Any] = {
            "customer_id": customer_id,
            "months": months,
            "count": len(txns),
            "aggregates": aggregates,
        }
        if include_list:
            result["transactions"] = [
                {
                    "date": t.date.strftime("%Y-%m-%d"),
                    "amount": round(t.amount, 2),
                    "direction": t.direction,
                    "category": t.category,
                    "description": t.description,
                }
                for t in txns[:40]
            ]
        return result


def _aggregate(txns: list[Transaction], cust: Optional[Customer],
               avg_balance: float, months: int) -> dict[str, Any]:
    credits = [t for t in txns if t.direction == "credit"]
    debits = [t for t in txns if t.direction == "debit"]
    total_credits = sum(t.amount for t in credits)
    total_debits = sum(t.amount for t in debits)

    salaries = sorted(
        [t for t in txns if t.category == "salary"], key=lambda t: t.date
    )
    salary_trend = _salary_trend(salaries)

    emi_total = sum(t.amount for t in txns if t.category == "emi")
    monthly_income = (cust.annual_income / 12.0) if cust else 0.0
    monthly_emi = emi_total / max(1, months)
    emi_to_income = (monthly_emi / monthly_income) if monthly_income else 0.0

    by_cat: dict[str, float] = {}
    for t in debits:
        by_cat[t.category] = by_cat.get(t.category, 0.0) + t.amount
    top_categories = sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)[:5]

    # Idle balance: large average balance but low investment activity.
    invested = by_cat.get("investment", 0.0)
    idle_balance = avg_balance > 200_000 and invested < (avg_balance * 0.05)

    # Recent large discretionary spend (loan-intent signal): a shopping debit in
    # the last 30 days exceeding ~70% of monthly income.
    recent_cut = _NOW - timedelta(days=30)
    large_recent = max(
        (t.amount for t in debits
         if t.category == "shopping" and t.date >= recent_cut),
        default=0.0,
    )
    big_recent_spend = monthly_income > 0 and large_recent > monthly_income * 0.7

    return {
        "total_credits": round(total_credits, 2),
        "total_debits": round(total_debits, 2),
        "monthly_income_est": round(monthly_income, 2),
        "salary_trend_pct": round(salary_trend * 100, 1),
        "emi_to_income_ratio": round(emi_to_income, 3),
        "monthly_emi_est": round(monthly_emi, 2),
        "avg_balance": round(avg_balance, 2),
        "idle_balance_flag": bool(idle_balance),
        "recent_large_discretionary": round(large_recent, 2),
        "loan_intent_signal": bool(big_recent_spend),
        "top_categories": [{"category": c, "amount": round(a, 2)} for c, a in top_categories],
    }


def _salary_trend(salaries: list[Transaction]) -> float:
    """Relative change between earliest and latest salary credit in window."""
    if len(salaries) < 2:
        return 0.0
    first, last = salaries[0].amount, salaries[-1].amount
    if first <= 0:
        return 0.0
    return (last - first) / first
