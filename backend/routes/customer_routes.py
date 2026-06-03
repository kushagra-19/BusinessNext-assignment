"""Customer & product browse routes for the dashboard."""
from __future__ import annotations

from flask import Blueprint, jsonify, request

from services.customer_service import get_customer_360, query_customers
from services.product_service import list_products

customer_bp = Blueprint("customers", __name__, url_prefix="/api")


@customer_bp.get("/customers")
def list_customers():
    args = request.args
    rows = query_customers(
        segment=args.get("segment"),
        min_income=_f(args.get("min_income")),
        max_income=_f(args.get("max_income")),
        city=args.get("city"),
        min_balance=_f(args.get("min_balance")),
        min_credit_score=_i(args.get("min_credit_score")),
        excludes_product=args.get("excludes_product"),
        holds_product=args.get("holds_product"),
        limit=_i(args.get("limit")) or 25,
    )
    return jsonify({"count": len(rows), "customers": rows})


@customer_bp.get("/customers/<int:customer_id>")
def customer_detail(customer_id: int):
    record = get_customer_360(customer_id)
    if record is None:
        return jsonify({"error": "customer not found"}), 404
    return jsonify(record)


@customer_bp.get("/products")
def products():
    return jsonify({"products": list_products()})


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _i(v):
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
