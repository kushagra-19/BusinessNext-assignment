"""Propensity scoring — heuristic (default) + ML, behind a common interface.

Both scorers return the SAME shape::

    {score: 0-100, band: High|Medium|Low,
     factors: [{name, contribution, direction, explanation}], method, eligible}

so the agent and UI are identical regardless of which engine is active
(``SCORER=heuristic|ml``). Each factor carries a signed contribution and a
human-readable "why" — this is the explainability the brief asks for.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Optional

from config import config
from logging_config import get_logger
from services.customer_service import get_customer_record
from services.product_service import check_eligibility, resolve_product
from services.transaction_service import get_transactions

log = get_logger("service.scoring")


def _band(score: float) -> str:
    if score >= 66:
        return "High"
    if score >= 40:
        return "Medium"
    return "Low"


class Scorer(ABC):
    method: str = "base"

    @abstractmethod
    def score(self, customer: dict, product: dict, txn_agg: dict) -> dict[str, Any]:
        ...


class HeuristicScorer(Scorer):
    """Transparent weighted-feature model. Every feature => a signed factor."""

    method = "heuristic"

    def score(self, customer: dict, product: dict, txn_agg: dict) -> dict[str, Any]:
        factors: list[dict[str, Any]] = []

        # Hard gate: ineligible => score 0, single explanatory factor.
        elig = check_eligibility(customer, product)
        if not elig["eligible"]:
            return {
                "score": 0,
                "band": "Low",
                "eligible": False,
                "method": self.method,
                "factors": [{
                    "name": "eligibility",
                    "contribution": -100,
                    "direction": "negative",
                    "explanation": "Fails eligibility: " + "; ".join(elig["reasons"]),
                }],
            }

        base = 35.0  # eligible baseline

        # 1) Salary-credit trend (rising income).
        trend = txn_agg.get("salary_trend_pct", 0.0)
        if trend > 8:
            factors.append(_f("salary_trend", +18, "positive",
                              f"Salary credits rising {trend:.0f}% over the window — growing repayment capacity."))
        elif trend > 2:
            factors.append(_f("salary_trend", +8, "positive",
                              f"Mild salary growth ({trend:.0f}%)."))
        elif trend < -3:
            factors.append(_f("salary_trend", -8, "negative",
                              f"Declining salary credits ({trend:.0f}%)."))

        # 2) Balance buffer / idle balance.
        if txn_agg.get("idle_balance_flag"):
            factors.append(_f("idle_balance", +10, "positive",
                              f"High idle balance (~₹{txn_agg.get('avg_balance', 0):,.0f}) with low investment — capacity to take on a product."))

        # 3) EMI-to-income load.
        emi = txn_agg.get("emi_to_income_ratio", 0.0)
        if emi > 0.45:
            factors.append(_f("emi_load", -22, "negative",
                              f"High existing-EMI load ({emi*100:.0f}% of income) — limited headroom."))
        elif emi < 0.15:
            factors.append(_f("emi_load", +12, "positive",
                              f"Low existing-EMI load ({emi*100:.0f}% of income) — comfortable to service new credit."))

        # 4) Relationship tenure.
        tenure = customer.get("relationship_tenure_months", 0)
        if tenure >= 36:
            factors.append(_f("tenure", +10, "positive",
                              f"Long-standing relationship ({tenure} months) — high trust/retention."))
        elif tenure < 6:
            factors.append(_f("tenure", -6, "negative",
                              f"New relationship ({tenure} months)."))

        # 5) Credit-score band.
        cs = customer.get("credit_score", 0)
        if cs >= 760:
            factors.append(_f("credit_score", +15, "positive", f"Excellent credit score ({cs})."))
        elif cs >= 720:
            factors.append(_f("credit_score", +8, "positive", f"Strong credit score ({cs})."))
        elif cs < 670:
            factors.append(_f("credit_score", -12, "negative", f"Sub-par credit score ({cs})."))

        # 6) Recent large discretionary spend => loan-intent signal.
        if txn_agg.get("loan_intent_signal") and product["category"] in ("Personal Loan",):
            factors.append(_f("loan_intent", +16, "positive",
                              f"Recent large discretionary purchase (₹{txn_agg.get('recent_large_discretionary',0):,.0f}) suggests financing need."))

        # 7) Already holds the product category => suppress.
        if product["category"] in customer.get("held_categories", []):
            factors.append(_f("already_holds", -30, "negative",
                              f"Already holds a {product['category']} — low cross-sell value."))

        # 8) Segment fit for premium products.
        if product["category"] in ("Home Loan", "Credit Card") and customer.get("segment") == "Mass":
            factors.append(_f("segment_fit", -6, "negative",
                              "Mass segment for a premium product — weaker fit."))
        elif customer.get("segment") in ("Affluent", "HNI"):
            factors.append(_f("segment_fit", +6, "positive",
                              f"{customer.get('segment')} segment — strong product affinity."))

        score = base + sum(f["contribution"] for f in factors)
        score = max(0.0, min(100.0, score))
        factors.sort(key=lambda f: abs(f["contribution"]), reverse=True)

        return {
            "score": round(score, 1),
            "band": _band(score),
            "eligible": True,
            "method": self.method,
            "factors": factors,
        }


def _f(name: str, contribution: float, direction: str, explanation: str) -> dict[str, Any]:
    return {"name": name, "contribution": contribution, "direction": direction,
            "explanation": explanation}


# ── Scorer factory ──────────────────────────────────────────────────────
_ml_scorer_singleton: Optional[Scorer] = None


def get_scorer(method: Optional[str] = None) -> Scorer:
    """Return the requested scorer. Falls back to heuristic if ML unavailable."""
    method = (method or config.SCORER or "heuristic").lower()
    if method == "ml":
        ml = _try_load_ml_scorer()
        if ml is not None:
            log.debug("Using the trained machine-learning model to score.")
            return ml
        log.warning("The machine-learning model was requested but isn't available; "
                    "using the transparent rule-based scorer instead.")
    return HeuristicScorer()


def _try_load_ml_scorer() -> Optional[Scorer]:
    global _ml_scorer_singleton
    if _ml_scorer_singleton is not None:
        return _ml_scorer_singleton
    try:
        from ml.ml_scorer import MLScorer  # local import to avoid sklearn cost when unused

        scorer = MLScorer()
        if scorer.available:
            _ml_scorer_singleton = scorer
            return scorer
    except Exception:
        return None
    return None


def score_conversion_propensity(
    customer_id: int, product_category: str, *, method: Optional[str] = None
) -> dict[str, Any]:
    """Public entry used by the scoring tool."""
    customer = get_customer_record(customer_id)
    if customer is None:
        log.warning(f"Cannot score: customer #{customer_id} was not found.")
        return {"error": f"customer {customer_id} not found"}
    product = resolve_product(product_category)
    if product is None:
        log.warning(f"Cannot score: '{product_category}' is not a product we offer.")
        return {"error": f"unknown product category '{product_category}'"}
    log.info(f"Scoring how likely {customer['name']} (customer #{customer_id}) is to take a "
             f"{product['name']}.")
    txn_agg = get_transactions(customer_id, months=6, include_list=False)["aggregates"]

    scorer = get_scorer(method)
    result = scorer.score(customer, product, txn_agg)
    top_factor = result["factors"][0]["explanation"] if result.get("factors") else ""
    log.info(f"Result for {customer['name']}: score {result['score']}/100 "
             f"({result['band']} likelihood). Main reason: {top_factor}")
    result.update({
        "customer_id": customer_id,
        "customer_name": customer["name"],
        "product_category": product["category"],
        "product_name": product["name"],
    })
    return result
