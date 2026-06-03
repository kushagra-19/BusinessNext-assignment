"""Product catalog, eligibility checks, and next-best-offer ranking."""
from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select

from db.database import session_scope
from logging_config import get_logger
from models import Product

log = get_logger("service.product")


def _product_dict(p: Product) -> dict[str, Any]:
    return {
        "id": p.id,
        "name": p.name,
        "category": p.category,
        "min_income": p.min_income,
        "min_credit_score": p.min_credit_score,
        "base_interest_rate": p.base_interest_rate,
        "description": p.description,
        "eligibility_rules": p.eligibility_rules or {},
    }


def list_products() -> list[dict[str, Any]]:
    with session_scope() as s:
        return [_product_dict(p) for p in s.execute(select(Product)).scalars().all()]


def resolve_product(name_or_category: str) -> Optional[dict[str, Any]]:
    """Resolve a free-text product reference to a single product dict.

    Matches on exact name, then category (returns the first/cheapest in that
    category), then a loose case-insensitive contains match.
    """
    if not name_or_category:
        return None
    needle = name_or_category.strip().lower()
    products = list_products()
    # exact name
    for p in products:
        if p["name"].lower() == needle:
            return p
    # exact category — pick lowest base rate as the headline product
    cat_matches = [p for p in products if p["category"].lower() == needle]
    if cat_matches:
        return sorted(cat_matches, key=lambda p: p["base_interest_rate"])[0]
    # contains
    for p in products:
        if needle in p["name"].lower() or needle in p["category"].lower():
            return p
    return None


def check_eligibility(customer: dict, product: dict) -> dict[str, Any]:
    """Deterministic eligibility check. Returns {eligible, reasons:[...]}."""
    reasons: list[str] = []
    rules = product.get("eligibility_rules", {}) or {}

    if customer.get("annual_income", 0) < product.get("min_income", 0):
        reasons.append(
            f"income ₹{customer.get('annual_income',0):,.0f} < required ₹{product.get('min_income',0):,.0f}")
    if customer.get("credit_score", 0) < product.get("min_credit_score", 0):
        reasons.append(
            f"credit score {customer.get('credit_score',0)} < required {product.get('min_credit_score',0)}")

    age = customer.get("age", 0)
    if "min_age" in rules and age < rules["min_age"]:
        reasons.append(f"age {age} < min {rules['min_age']}")
    if "max_age" in rules and age > rules["max_age"]:
        reasons.append(f"age {age} > max {rules['max_age']}")
    if "min_tenure_months" in rules and \
            customer.get("relationship_tenure_months", 0) < rules["min_tenure_months"]:
        reasons.append(
            f"tenure {customer.get('relationship_tenure_months',0)}m < min {rules['min_tenure_months']}m")
    if "min_balance" in rules and customer.get("balance", 0) < rules["min_balance"]:
        reasons.append(
            f"balance ₹{customer.get('balance',0):,.0f} < min ₹{rules['min_balance']:,.0f}")

    return {"eligible": len(reasons) == 0, "reasons": reasons}


def recommend_products(customer_id: int, *, goal: str = "any",
                       method: Optional[str] = None) -> dict[str, Any]:
    """Rank eligible next-best products for a customer with fit + propensity.

    Imports scoring lazily to avoid a circular import (scoring depends on this
    module for eligibility/resolution).
    """
    from services.customer_service import get_customer_record
    from services.scoring_service import get_scorer
    from services.transaction_service import get_transactions

    customer = get_customer_record(customer_id)
    if customer is None:
        log.warning(f"Cannot recommend products: customer #{customer_id} was not found.")
        return {"error": f"customer {customer_id} not found"}
    log.info(f"Working out the best products to offer {customer['name']} (customer #{customer_id}); "
             f"goal: {goal}.")

    txn_agg = get_transactions(customer_id, months=6, include_list=False)["aggregates"]
    scorer = get_scorer(method)

    products = list_products()
    if goal and goal.lower() != "any":
        target = resolve_product(goal)
        if target is not None:
            # Keep the whole category so we can still rank within it.
            products = [p for p in products if p["category"] == target["category"]] or products

    ranked: list[dict[str, Any]] = []
    held = set(customer.get("held_categories", []))
    for p in products:
        elig = check_eligibility(customer, p)
        prop = scorer.score(customer, p, txn_agg)
        ranked.append({
            "product_id": p["id"],
            "product": p["name"],
            "category": p["category"],
            "interest_rate": p["base_interest_rate"],
            "eligible": elig["eligible"],
            "eligibility_reasons": elig["reasons"],
            "already_held": p["category"] in held,
            "propensity_score": prop["score"],
            "band": prop["band"],
            "fit_reason": _fit_reason(prop, elig, p),
            "top_factors": prop["factors"][:3],
        })

    # Rank: eligible first, then by propensity, de-prioritize already-held.
    ranked.sort(key=lambda r: (r["eligible"], not r["already_held"], r["propensity_score"]),
                reverse=True)
    best = ranked[0] if ranked else {}
    log.info(f"Top recommendation for {customer['name']}: {best.get('product')} "
             f"({best.get('band')} likelihood, "
             f"{'eligible' if best.get('eligible') else 'not eligible'}).")
    return {
        "customer_id": customer_id,
        "customer_name": customer["name"],
        "goal": goal,
        "recommendations": ranked,
    }


def _fit_reason(prop: dict, elig: dict, product: dict) -> str:
    if not elig["eligible"]:
        return "Not eligible: " + "; ".join(elig["reasons"])
    top = prop["factors"][0]["explanation"] if prop.get("factors") else "Eligible."
    return f"{prop['band']} propensity ({prop['score']}). {top}"
