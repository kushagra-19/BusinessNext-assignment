"""query_customers tool — filter the customer base."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from agent.tools.base import Tool
from services.customer_service import query_customers


class QueryCustomersArgs(BaseModel):
    segment: Optional[str] = Field(None, description="Customer segment: Mass | Affluent | HNI")
    min_income: Optional[float] = Field(None, description="Minimum annual income (INR)")
    max_income: Optional[float] = Field(None, description="Maximum annual income (INR)")
    city: Optional[str] = Field(None, description="City filter")
    min_balance: Optional[float] = Field(None, description="Minimum total account balance (INR)")
    holds_product: Optional[str] = Field(None, description="Only customers who hold this product category")
    excludes_product: Optional[str] = Field(
        None, description="Exclude customers who already hold this product category")
    min_credit_score: Optional[int] = Field(None, description="Minimum credit score")
    limit: int = Field(20, description="Max rows to return (default 20)")


class QueryCustomersTool(Tool):
    name = "query_customers"
    description = (
        "Filter and rank the bank's customer base by segment, income, city, balance, "
        "credit score, and product holdings. Returns compact customer summaries ordered "
        "by balance. Use this first to find candidate customers."
    )
    args_model = QueryCustomersArgs

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        rows = query_customers(**kwargs)
        return {
            "count": len(rows),
            "customers": rows,
            "filters_applied": {k: v for k, v in kwargs.items() if v is not None},
        }
