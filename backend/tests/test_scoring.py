"""Scoring tests: explainability, eligibility gate, monotonic behavior."""
from __future__ import annotations

from services.product_service import resolve_product
from services.scoring_service import HeuristicScorer, score_conversion_propensity


def _base_customer(**over):
    c = {
        "id": 1, "name": "Test", "age": 35, "segment": "Affluent",
        "annual_income": 1_200_000, "credit_score": 760,
        "relationship_tenure_months": 48, "balance": 500_000,
        "avg_balance_3m": 480_000, "held_categories": [],
    }
    c.update(over)
    return c


def _agg(**over):
    a = {"salary_trend_pct": 12.0, "emi_to_income_ratio": 0.1, "idle_balance_flag": False,
         "loan_intent_signal": True, "recent_large_discretionary": 90000, "avg_balance": 480000}
    a.update(over)
    return a


def test_factors_present_and_explained():
    scorer = HeuristicScorer()
    prod = resolve_product("Personal Loan")
    res = scorer.score(_base_customer(), prod, _agg())
    assert res["factors"], "must return explanatory factors"
    for f in res["factors"]:
        assert {"name", "contribution", "direction", "explanation"} <= set(f)
        assert f["explanation"]  # human-readable why


def test_eligibility_failure_is_hard_zero():
    scorer = HeuristicScorer()
    prod = resolve_product("Home Loan")  # needs high income + credit + tenure
    poor = _base_customer(annual_income=200_000, credit_score=600, relationship_tenure_months=1)
    res = scorer.score(poor, prod, _agg())
    assert res["score"] == 0
    assert res["eligible"] is False


def test_high_emi_load_reduces_score():
    scorer = HeuristicScorer()
    prod = resolve_product("Personal Loan")
    low = scorer.score(_base_customer(), prod, _agg(emi_to_income_ratio=0.05))["score"]
    high = scorer.score(_base_customer(), prod, _agg(emi_to_income_ratio=0.6))["score"]
    assert high < low, "higher existing EMI burden should lower propensity"


def test_already_holding_suppresses_score():
    scorer = HeuristicScorer()
    prod = resolve_product("Personal Loan")
    without = scorer.score(_base_customer(held_categories=[]), prod, _agg())["score"]
    holds = scorer.score(_base_customer(held_categories=["Personal Loan"]), prod, _agg())["score"]
    assert holds < without


def test_factors_sorted_by_absolute_contribution():
    scorer = HeuristicScorer()
    prod = resolve_product("Personal Loan")
    res = scorer.score(_base_customer(), prod, _agg())
    contribs = [abs(f["contribution"]) for f in res["factors"]]
    assert contribs == sorted(contribs, reverse=True)


def test_public_entry_resolves_real_customer():
    res = score_conversion_propensity(1, "Personal Loan", method="heuristic")
    assert res.get("customer_id") == 1
    assert "score" in res
