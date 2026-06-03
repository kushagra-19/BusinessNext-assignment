"""Tool-layer tests: schemas export cleanly, registry executes & recovers."""
from __future__ import annotations

from agent.tools.registry import build_default_registry


def test_registry_has_six_tools():
    reg = build_default_registry()
    assert len(reg.names()) == 6
    assert set(reg.names()) == {
        "query_customers", "get_transactions", "score_conversion_propensity",
        "recommend_products", "generate_outreach_message", "compliance_check",
    }


def test_all_tools_export_valid_schema():
    reg = build_default_registry()
    for schema in reg.schemas():
        assert "name" in schema and "description" in schema
        params = schema["parameters"]
        assert params["type"] == "object"
        assert isinstance(params["properties"], dict)
        assert isinstance(params["required"], list)


def test_query_customers_tool_returns_rows():
    reg = build_default_registry()
    out = reg.execute("query_customers", {"min_credit_score": 700, "limit": 5})
    assert "customers" in out
    assert out["count"] <= 5
    for c in out["customers"]:
        assert c["credit_score"] >= 700  # filter actually applied (not hardcoded)


def test_unknown_tool_becomes_observation_not_crash():
    reg = build_default_registry()
    out = reg.execute("does_not_exist", {})
    assert "error" in out
    assert "available_tools" in out


def test_invalid_args_become_observation():
    reg = build_default_registry()
    # missing required customer_id
    out = reg.execute("get_transactions", {})
    assert out.get("error") == "invalid arguments"


def test_tool_chain_is_grounded():
    """A query -> score chain returns data tied to real ids, not constants."""
    reg = build_default_registry()
    q = reg.execute("query_customers", {"min_income": 800000, "min_credit_score": 720, "limit": 3})
    assert q["count"] >= 1
    cid = q["customers"][0]["id"]
    sc = reg.execute("score_conversion_propensity",
                     {"customer_id": cid, "product_category": "Personal Loan"})
    assert sc["customer_id"] == cid
    assert 0 <= sc["score"] <= 100
    assert sc["band"] in ("High", "Medium", "Low")
