"""Compliance rule-engine tests."""
from __future__ import annotations

from services.compliance_service import compliance_check

GOOD = ("Hi Asha, as a valued customer you're pre-qualified for our Personal Loan at 12.5% p.a. "
        "(T&C apply). Want the details? Reply STOP to opt out.")


def test_clean_message_passes():
    res = compliance_check(GOOD, "Personal Loan")
    assert res["pass"] is True
    assert res["violations"] == []


def test_guaranteed_returns_flagged():
    res = compliance_check("Invest now for guaranteed returns! Reply STOP to opt out.", "Mutual Fund")
    rules = {v["rule"] for v in res["violations"]}
    assert "no_guaranteed_returns" in rules
    assert res["pass"] is False


def test_missing_opt_out_flagged():
    res = compliance_check("Hi, check out our new FD at 7.25% p.a. (T&C apply).", "Fixed Deposit")
    rules = {v["rule"] for v in res["violations"]}
    assert "opt_out_required" in rules


def test_false_urgency_flagged():
    res = compliance_check("Act now or lose forever! Reply STOP to opt out.", "")
    rules = {v["rule"] for v in res["violations"]}
    assert "no_false_urgency" in rules
    assert res["pass"] is False


def test_rate_without_terms_flagged():
    res = compliance_check("Get a loan at 9% today. Reply STOP to opt out.", "Personal Loan")
    rules = {v["rule"] for v in res["violations"]}
    assert "rate_needs_terms" in rules


def test_raw_pii_flagged():
    res = compliance_check("Your account 123456789012 is eligible. Reply STOP to opt out.", "")
    rules = {v["rule"] for v in res["violations"]}
    assert "no_raw_pii" in rules
    assert res["pass"] is False


def test_suggested_fix_present_on_failure():
    res = compliance_check("Guaranteed returns!", "Mutual Fund")
    assert res["suggested_fix"]
