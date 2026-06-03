"""score_conversion_propensity tool — explainable propensity score."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from agent.tools.base import Tool
from services.scoring_service import score_conversion_propensity


class ScoreArgs(BaseModel):
    customer_id: int = Field(..., description="Customer id to score")
    product_category: str = Field(
        ..., description="Product/category to score for, e.g. 'Personal Loan', 'Fixed Deposit'")
    method: Optional[str] = Field(
        None, description="Scoring engine: 'heuristic' or 'ml' (defaults to configured scorer)")


class ScoreConversionPropensityTool(Tool):
    name = "score_conversion_propensity"
    description = (
        "Score a customer's likelihood (0-100, with High/Medium/Low band) of converting for a "
        "product. Returns signed contributing factors, each with a human-readable explanation — "
        "this is the explainability behind every recommendation. Eligibility failure yields a "
        "hard zero with the reason."
    )
    args_model = ScoreArgs

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        return score_conversion_propensity(
            kwargs["customer_id"], kwargs["product_category"], method=kwargs.get("method")
        )
