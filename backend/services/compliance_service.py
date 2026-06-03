"""Compliance guardrails for outbound banking communication.

Deterministic rule engine (regex + heuristics) returning structured
violations. The agent calls this after drafting a message and revises on
failure — a visible closed-loop correction in the trace.

Rule set (BFSI-credible):
  * No guaranteed-return / "assured" / "risk-free" claims.
  * No misleading/absent APR when a rate is quoted.
  * No false urgency ("act now or lose forever").
  * Mandatory opt-out line ("Reply STOP to opt out").
  * No raw sensitive PII (account / card / Aadhaar-like numbers).
  * Length/format sane for WhatsApp.
"""
from __future__ import annotations

import re
from typing import Any

from logging_config import get_logger

log = get_logger("service.compliance")

OPT_OUT_PATTERNS = [r"reply\s+stop", r"opt[\s-]?out", r"unsubscribe"]

GUARANTEE_TERMS = [
    r"guaranteed?\s+returns?", r"assured\s+returns?", r"risk[\s-]?free",
    r"100%\s+safe", r"no\s+risk", r"guaranteed\s+approval", r"definitely\s+get",
]

URGENCY_TERMS = [
    r"act\s+now\s+or", r"last\s+chance", r"offer\s+expires?\s+today",
    r"hurry\b", r"limited\s+time\s+only", r"or\s+lose\s+(it\s+)?forever",
]

# Rate mentioned (e.g. "8.6%") — must be paired with APR/terms language.
RATE_PATTERN = re.compile(r"\b\d{1,2}(\.\d{1,2})?\s?%")
APR_CONTEXT = [r"\bapr\b", r"per\s+annum", r"p\.?a\.?", r"\*?t&?c\s*apply",
               r"terms?\s+(and|&)\s+conditions", r"interest\s+rate"]

# Raw PII: long digit runs (account/card), Aadhaar 12-digit, PAN-like.
PII_PATTERNS = [
    (r"\b\d{12,}\b", "12+ digit number (account/Aadhaar)"),
    (r"\b(?:\d[ -]?){13,19}\b", "card-number-like sequence"),
    (r"\b[A-Z]{5}\d{4}[A-Z]\b", "PAN-like identifier"),
]

MAX_LEN = 1000
MIN_LEN = 20


def _find(patterns: list[str], text: str) -> list[str]:
    hits = []
    for pat in patterns:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            hits.append(m.group(0))
    return hits


def compliance_check(message_text: str, product: str = "") -> dict[str, Any]:
    """Validate a message. Returns {pass, violations:[...], suggested_fix}."""
    text = message_text or ""
    violations: list[dict[str, Any]] = []

    for snip in _find(GUARANTEE_TERMS, text):
        violations.append(_v("no_guaranteed_returns", "high", snip,
                             "Avoid guaranteed/assured/risk-free claims — they are misleading and non-compliant."))

    for snip in _find(URGENCY_TERMS, text):
        violations.append(_v("no_false_urgency", "medium", snip,
                             "Remove artificial urgency / pressure language."))

    # Rate quoted without APR/terms context.
    if RATE_PATTERN.search(text) and not _find(APR_CONTEXT, text):
        m = RATE_PATTERN.search(text)
        violations.append(_v("rate_needs_terms", "medium", m.group(0),
                             "A quoted rate must be accompanied by APR / 'p.a.' and 'T&C apply'."))

    for pat, label in PII_PATTERNS:
        for m in re.finditer(pat, text):
            violations.append(_v("no_raw_pii", "high", m.group(0),
                                 f"Remove {label} — do not expose sensitive PII over WhatsApp."))

    # Mandatory opt-out.
    if not _find(OPT_OUT_PATTERNS, text):
        violations.append(_v("opt_out_required", "high", "",
                             "Add a mandatory opt-out line, e.g. 'Reply STOP to opt out.'"))

    # Length / format.
    if len(text) > MAX_LEN:
        violations.append(_v("length", "low", f"{len(text)} chars",
                             f"Trim message below {MAX_LEN} characters for WhatsApp."))
    if len(text.strip()) < MIN_LEN:
        violations.append(_v("length", "low", f"{len(text)} chars",
                             "Message is too short to be meaningful."))

    passed = all(v["severity"] != "high" for v in violations) and not any(
        v["rule"] == "no_false_urgency" for v in violations)

    if passed:
        log.info("Compliance check PASSED — the message follows the banking communication rules.")
    else:
        broken = ", ".join(sorted({v["rule"] for v in violations}))
        log.warning(f"Compliance check FAILED — {len(violations)} issue(s) found: {broken}. "
                    f"The agent will need to fix and re-check the message.")

    return {
        "pass": passed,
        "violations": violations,
        "suggested_fix": _suggest_fix(violations),
        "product": product,
    }


def _v(rule: str, severity: str, snippet: str, fix: str) -> dict[str, Any]:
    return {"rule": rule, "severity": severity, "snippet": snippet, "fix": fix}


def _suggest_fix(violations: list[dict]) -> str:
    if not violations:
        return ""
    return " ".join(dict.fromkeys(v["fix"] for v in violations))  # dedupe, keep order
