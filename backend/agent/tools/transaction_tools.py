"""get_transactions tool — retrieve & aggregate a customer's transactions."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from agent.tools.base import Tool
from services.transaction_service import get_transactions


class GetTransactionsArgs(BaseModel):
    customer_id: int = Field(..., description="Customer id to fetch transactions for")
    months: int = Field(6, description="Look-back window in months (default 6)")
    category: Optional[str] = Field(
        None, description="Optional category filter: salary|emi|rent|shopping|investment|utility")


class GetTransactionsTool(Tool):
    name = "get_transactions"
    description = (
        "Retrieve recent transactions for a customer plus computed behavioral aggregates: "
        "salary trend, EMI-to-income ratio, idle-balance flag, recent large discretionary "
        "spend (loan-intent signal), and top spend categories. Use to understand a "
        "customer's financial behavior before scoring."
    )
    args_model = GetTransactionsArgs

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        return get_transactions(
            kwargs["customer_id"],
            months=kwargs.get("months", 6),
            category=kwargs.get("category"),
        )
