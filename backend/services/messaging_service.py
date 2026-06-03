"""Personalized WhatsApp outreach generation.

Pure logic: builds a draft *grounded in real customer facts* (pulled via the
customer/transaction services) so nothing is fabricated. The text is
compliant-by-construction (opt-out line, 'p.a.', 'T&C apply'); the agent still
runs ``compliance_check`` afterward to demonstrate the closed loop.

LLM polish is optional and injected by the caller via ``polish_fn`` — that
keeps this module free of any LLM SDK while remaining extensible. If polish is
applied, the result is re-grounded: we still return the list of facts used so
the UI/agent can audit that no claim is invented.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

from logging_config import get_logger
from services.customer_service import get_customer_record
from services.product_service import resolve_product
from services.transaction_service import get_transactions

log = get_logger("service.messaging")

OPT_OUT_LINE = "Reply STOP to opt out."


def _facts_for(customer: dict, product: dict, agg: dict) -> dict[str, Any]:
    """Extract the grounded facts a message may reference."""
    return {
        "first_name": customer["name"].split()[0],
        "full_name": customer["name"],
        "segment": customer["segment"],
        "tenure_months": customer["relationship_tenure_months"],
        "tenure_years": round(customer["relationship_tenure_months"] / 12.0, 1),
        "product_name": product["name"],
        "product_category": product["category"],
        "interest_rate": product["base_interest_rate"],
        "salary_trend_pct": agg.get("salary_trend_pct", 0.0),
        "idle_balance_flag": agg.get("idle_balance_flag", False),
        "loan_intent_signal": agg.get("loan_intent_signal", False),
        "last_interaction_note": (customer.get("interaction_notes") or [None])[0],
    }


def _template_draft(facts: dict, tone: str, max_length: int) -> str:
    name = facts["first_name"]
    prod = facts["product_name"]
    rate = facts["interest_rate"]

    # Choose a personalized hook from grounded signals (no fabrication).
    if facts["loan_intent_signal"] and facts["product_category"] == "Personal Loan":
        hook = "Noticed you may have an upcoming big expense"
    elif facts["idle_balance_flag"]:
        hook = "Your savings could be working harder for you"
    elif facts["salary_trend_pct"] > 8:
        hook = "With your growing income"
    elif facts["tenure_years"] >= 3:
        hook = f"As a valued customer of {facts['tenure_years']:.0f}+ years"
    else:
        hook = "Based on your profile"

    greeting = f"Dear {facts['full_name']}," if tone == "formal" else f"Hi {name},"

    rate_clause = f" at {rate}% p.a. (T&C apply)" if rate and rate > 0 else " (T&C apply)"

    body = (
        f"{hook}, you're pre-qualified to explore our {prod}{rate_clause}. "
        f"It could be a strong fit for your needs. "
        f"Would you like me to share the details?"
    )

    msg = f"{greeting}\n\n{body}\n\n{OPT_OUT_LINE}"
    if len(msg) > max_length:
        # Tighten without dropping the compliance line.
        body = (f"{hook}, you're pre-qualified for our {prod}{rate_clause}. "
                f"Interested in the details?")
        msg = f"{greeting}\n\n{body}\n\n{OPT_OUT_LINE}"
    return msg


def _ensure_compliant_shell(text: str, rate: float) -> str:
    """Guarantee opt-out + terms survive any LLM polish."""
    low = text.lower()
    if "stop" not in low and "opt out" not in low and "opt-out" not in low:
        text = text.rstrip() + f"\n\n{OPT_OUT_LINE}"
    if rate and rate > 0 and "p.a" not in low and "apr" not in low and "t&c" not in low:
        text = text.rstrip() + " (T&C apply)"
    return text


def generate_outreach_message(
    customer_id: int,
    product: str,
    *,
    tone: str = "friendly",
    max_length: int = 480,
    language: str = "English",
    polish_fn: Optional[Callable[[str, dict], str]] = None,
) -> dict[str, Any]:
    """Draft a grounded WhatsApp message. ``polish_fn(prompt, facts)->str`` optional."""
    customer = get_customer_record(customer_id)
    if customer is None:
        log.warning(f"Cannot write a message: customer #{customer_id} was not found.")
        return {"error": f"customer {customer_id} not found"}
    prod = resolve_product(product)
    if prod is None:
        log.warning(f"Cannot write a message: '{product}' is not a product we offer.")
        return {"error": f"unknown product '{product}'"}
    log.info(f"Writing a {tone} WhatsApp message in {language} for {customer['name']} "
             f"about the {prod['name']}.")
    agg = get_transactions(customer_id, months=6, include_list=False)["aggregates"]
    facts = _facts_for(customer, prod, agg)

    draft = _template_draft(facts, tone, max_length)

    polished_by = "template"
    if polish_fn is not None:
        try:
            instruction = (
                f"Rewrite this bank outreach WhatsApp message to be warm, concise and "
                f"personalized in {language}, tone={tone}, under {max_length} chars. "
                f"You MUST only use these grounded facts and invent nothing: {facts}. "
                f"Keep an opt-out line and 'T&C apply'. Message:\n{draft}"
            )
            candidate = polish_fn(instruction, facts)
            if candidate and isinstance(candidate, str) and len(candidate.strip()) >= 20:
                draft = _ensure_compliant_shell(candidate.strip(), facts["interest_rate"])
                polished_by = "llm"
        except Exception as e:  # noqa: BLE001
            # Polish is best-effort; the grounded template already stands.
            log.warning(f"The AI could not polish the message ({e}); using the safe template version.")
            polished_by = "template"

    log.info(f"Message for {customer['name']} is ready "
             f"({'AI-polished' if polished_by == 'llm' else 'from the safe template'}, "
             f"{len(draft)} characters).")
    return {
        "customer_id": customer_id,
        "customer_name": customer["name"],
        "phone": customer.get("phone"),
        "product": prod["name"],
        "tone": tone,
        "language": language,
        "message": draft,
        "facts_used": facts,
        "generated_by": polished_by,
    }
