"""Shared feature engineering for the ML scorer.

Builds a numeric feature vector for a (customer, product) pair from the same
behavioral aggregates the heuristic uses — so the two engines are comparable
and the ML ``factors`` map back to interpretable names.
"""
from __future__ import annotations

from typing import Any

FEATURE_NAMES = [
    "annual_income",
    "credit_score",
    "tenure_months",
    "balance",
    "salary_trend_pct",
    "emi_to_income",
    "idle_balance",
    "loan_intent",
    "is_affluent_or_hni",
    "already_holds",
]

# Human-readable explanations keyed by feature, parameterized by value.
EXPLAIN = {
    "annual_income": lambda v: f"Annual income ₹{v:,.0f}.",
    "credit_score": lambda v: f"Credit score {int(v)}.",
    "tenure_months": lambda v: f"Relationship tenure {int(v)} months.",
    "balance": lambda v: f"Total balance ₹{v:,.0f}.",
    "salary_trend_pct": lambda v: f"Salary trend {v:.0f}%.",
    "emi_to_income": lambda v: f"EMI-to-income ratio {v:.2f}.",
    "idle_balance": lambda v: "High idle balance." if v else "No idle-balance flag.",
    "loan_intent": lambda v: "Recent large discretionary spend (loan intent)." if v else "No recent loan-intent signal.",
    "is_affluent_or_hni": lambda v: "Affluent/HNI segment." if v else "Mass segment.",
    "already_holds": lambda v: "Already holds this product category." if v else "Does not hold this category.",
}


def build_features(customer: dict[str, Any], product: dict[str, Any],
                   agg: dict[str, Any]) -> dict[str, float]:
    return {
        "annual_income": float(customer.get("annual_income", 0)),
        "credit_score": float(customer.get("credit_score", 0)),
        "tenure_months": float(customer.get("relationship_tenure_months", 0)),
        "balance": float(customer.get("balance", 0)),
        "salary_trend_pct": float(agg.get("salary_trend_pct", 0.0)),
        "emi_to_income": float(agg.get("emi_to_income_ratio", 0.0)),
        "idle_balance": 1.0 if agg.get("idle_balance_flag") else 0.0,
        "loan_intent": 1.0 if agg.get("loan_intent_signal") else 0.0,
        "is_affluent_or_hni": 1.0 if customer.get("segment") in ("Affluent", "HNI") else 0.0,
        "already_holds": 1.0 if product.get("category") in customer.get("held_categories", []) else 0.0,
    }


def vectorize(features: dict[str, float]) -> list[float]:
    return [features[name] for name in FEATURE_NAMES]
