"""recommend_products tool — next-best-offer ranking for a customer."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from agent.tools.base import Tool
from services.product_service import recommend_products


class RecommendArgs(BaseModel):
    customer_id: int = Field(..., description="Customer id to recommend products for")
    goal: str = Field("any", description="Target product/category, or 'any' to rank all")
    method: Optional[str] = Field(None, description="Scoring engine: 'heuristic' or 'ml'")


class RecommendProductsTool(Tool):
    name = "recommend_products"
    description = (
        "Rank eligible next-best products for a customer. Each recommendation includes "
        "eligibility pass/fail with reasons, a fit explanation, propensity score & band, and "
        "the top contributing factors. Use for next-best-offer / cross-sell questions."
    )
    args_model = RecommendArgs

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        return recommend_products(
            kwargs["customer_id"], goal=kwargs.get("goal", "any"), method=kwargs.get("method")
        )
