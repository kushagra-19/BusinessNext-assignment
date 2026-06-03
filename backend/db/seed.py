"""Synthetic data generator.

Run with ``python -m db.seed`` from the ``backend/`` directory. Idempotent:
drops & recreates all tables, then regenerates with a fixed RNG seed so the
dataset (and the demo) is fully reproducible.

Design intent
-------------
* ~1,000 customers across Mass / Affluent / HNI with *correlated* attributes
  (HNI => higher income, balance, credit score, longer tenure).
* Realistic monthly transaction patterns (salary credits, EMIs, rent,
  discretionary spend, investments) — these are the signals the heuristic
  scorer reads.
* A subset of customers is deliberately engineered into strong
  *personal-loan prospects* (salary growth + recent large discretionary spend
  + low existing-EMI load + good credit). The agent must still *discover*
  them via tools — nothing is hardcoded into the agent's outputs.
* A hidden ``converted`` label is drawn from a probabilistic function of the
  features and is used ONLY to train the optional ML model.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta

from faker import Faker

from db.database import engine, init_db, session_scope
from logging_config import get_logger

log = get_logger("db")
from models import (
    Account,
    Base,
    Customer,
    Holding,
    Interaction,
    Product,
    Transaction,
)

SEED = 42
# ~1.2k so demo references like customer #1042 resolve (plan §13 use cases).
N_CUSTOMERS = 1200
# Fraction of customers engineered into obvious personal-loan prospects.
HOT_PROSPECT_FRACTION = 0.12

fake = Faker("en_IN")
Faker.seed(SEED)
rng = random.Random(SEED)

CITIES = ["Mumbai", "Delhi", "Bengaluru", "Pune", "Hyderabad", "Chennai", "Kolkata", "Ahmedabad"]
OCCUPATIONS = [
    "Software Engineer", "Doctor", "Teacher", "Business Owner", "Consultant",
    "Accountant", "Sales Manager", "Architect", "Civil Servant", "Pharmacist",
]
RISK_PROFILES = ["Conservative", "Moderate", "Aggressive"]

# ── Product catalog ─────────────────────────────────────────────────────
PRODUCTS = [
    dict(name="Personal Loan", category="Personal Loan", min_income=400000,
         min_credit_score=680, base_interest_rate=12.5,
         description="Unsecured personal loan up to 25L for verified salaried/self-employed.",
         eligibility_rules={"min_tenure_months": 6, "max_age": 60}),
    dict(name="Platinum Credit Card", category="Credit Card", min_income=600000,
         min_credit_score=720, base_interest_rate=36.0,
         description="Premium rewards card with lounge access and 5% cashback.",
         eligibility_rules={"min_tenure_months": 3, "max_age": 65}),
    dict(name="Smart Fixed Deposit", category="Fixed Deposit", min_income=0,
         min_credit_score=0, base_interest_rate=7.25,
         description="Flexible-tenure FD with 7.25% p.a. and partial-withdrawal facility.",
         eligibility_rules={"min_balance": 50000}),
    dict(name="Growth Mutual Fund", category="Mutual Fund", min_income=300000,
         min_credit_score=0, base_interest_rate=0.0,
         description="Diversified equity SIP for long-term wealth creation.",
         eligibility_rules={"min_age": 21}),
    dict(name="Home Loan", category="Home Loan", min_income=800000,
         min_credit_score=740, base_interest_rate=8.6,
         description="Home loan up to 1.5Cr at 8.6% with 30-year tenure.",
         eligibility_rules={"min_tenure_months": 12, "max_age": 60}),
    dict(name="Term Life Insurance", category="Insurance", min_income=300000,
         min_credit_score=0, base_interest_rate=0.0,
         description="Pure-protection term cover up to 1Cr at low premium.",
         eligibility_rules={"min_age": 18, "max_age": 60}),
    dict(name="Wealth Demat Account", category="Mutual Fund", min_income=500000,
         min_credit_score=0, base_interest_rate=0.0,
         description="Zero-brokerage demat for equities and ETFs.",
         eligibility_rules={"min_age": 21}),
    dict(name="Gold Loan", category="Personal Loan", min_income=200000,
         min_credit_score=600, base_interest_rate=10.0,
         description="Secured loan against gold at 10% with instant disbursal.",
         eligibility_rules={"max_age": 70}),
]


def _segment_attrs(segment: str) -> dict:
    """Return correlated income/credit/tenure draws for a segment."""
    if segment == "HNI":
        return dict(
            income=rng.uniform(2_500_000, 8_000_000),
            credit=rng.randint(760, 820),
            tenure=rng.randint(36, 180),
            balance=rng.uniform(800_000, 5_000_000),
        )
    if segment == "Affluent":
        return dict(
            income=rng.uniform(900_000, 2_500_000),
            credit=rng.randint(700, 790),
            tenure=rng.randint(18, 120),
            balance=rng.uniform(150_000, 900_000),
        )
    # Mass
    return dict(
        income=rng.uniform(250_000, 900_000),
        credit=rng.randint(620, 750),
        tenure=rng.randint(2, 72),
        balance=rng.uniform(5_000, 150_000),
    )


def _pick_segment() -> str:
    r = rng.random()
    if r < 0.10:
        return "HNI"
    if r < 0.40:
        return "Affluent"
    return "Mass"


def _converted_probability(c: Customer, hot: bool, emi_ratio: float, sal_growth: float) -> float:
    """Probabilistic label model for the hidden ``converted`` flag (ML only)."""
    p = 0.05
    p += 0.30 if hot else 0.0
    p += min(c.credit_score - 650, 0) * -0.0004  # poor credit hurts
    p += max(c.credit_score - 720, 0) * 0.0008    # strong credit helps
    p += 0.15 if sal_growth > 0.08 else 0.0
    p += -0.20 if emi_ratio > 0.45 else 0.0
    p += 0.08 if c.segment in ("Affluent", "HNI") else 0.0
    p += min(c.relationship_tenure_months, 60) * 0.0015
    return max(0.01, min(0.95, p))


def _make_transactions(account: Account, customer: Customer, hot: bool) -> tuple[list[Transaction], float, float]:
    """Generate ~12 months of monthly patterns. Returns (txns, emi_ratio, sal_growth)."""
    txns: list[Transaction] = []
    today = datetime(2026, 6, 1)
    monthly_salary = customer.annual_income / 12.0

    # Salary growth: hot prospects show a recent raise.
    sal_growth = rng.uniform(0.08, 0.22) if hot else rng.uniform(-0.02, 0.06)

    # EMI load: hot prospects deliberately have a LOW existing-EMI ratio.
    if hot:
        emi_ratio = rng.uniform(0.02, 0.12)
    else:
        emi_ratio = rng.uniform(0.0, 0.55)
    monthly_emi = monthly_salary * emi_ratio if account.account_type != "Current" else 0.0

    for m in range(12, 0, -1):
        month_date = today - timedelta(days=30 * m)
        growth_factor = 1.0 + sal_growth * ((12 - m) / 12.0)
        salary = monthly_salary * growth_factor

        if account.account_type in ("Salary", "Savings"):
            txns.append(Transaction(
                account=account, date=month_date + timedelta(days=1), amount=round(salary, 2),
                direction="credit", category="salary", channel="NEFT",
                description="Monthly salary credit",
            ))
        if monthly_emi > 0:
            txns.append(Transaction(
                account=account, date=month_date + timedelta(days=5), amount=round(monthly_emi, 2),
                direction="debit", category="emi", channel="AutoDebit",
                description="Existing loan EMI",
            ))
        # Rent / utilities / shopping
        txns.append(Transaction(
            account=account, date=month_date + timedelta(days=7),
            amount=round(salary * rng.uniform(0.12, 0.22), 2), direction="debit",
            category="rent", channel="UPI", description="Rent payment",
        ))
        txns.append(Transaction(
            account=account, date=month_date + timedelta(days=12),
            amount=round(salary * rng.uniform(0.03, 0.07), 2), direction="debit",
            category="utility", channel="UPI", description="Electricity/Internet",
        ))
        n_shop = rng.randint(2, 6)
        for _ in range(n_shop):
            txns.append(Transaction(
                account=account, date=month_date + timedelta(days=rng.randint(8, 27)),
                amount=round(salary * rng.uniform(0.02, 0.08), 2), direction="debit",
                category="shopping", channel="Card", description=fake.company()[:40],
            ))
        if customer.segment in ("Affluent", "HNI") and rng.random() < 0.6:
            txns.append(Transaction(
                account=account, date=month_date + timedelta(days=15),
                amount=round(salary * rng.uniform(0.1, 0.25), 2), direction="debit",
                category="investment", channel="NetBanking", description="SIP / investment",
            ))

    # Recent large discretionary spend => personal-loan intent signal for hot prospects.
    if hot:
        txns.append(Transaction(
            account=account, date=today - timedelta(days=rng.randint(3, 20)),
            amount=round(monthly_salary * rng.uniform(0.8, 1.6), 2), direction="debit",
            category="shopping", channel="Card",
            description="Large purchase (electronics/travel)",
        ))
    return txns, emi_ratio, sal_growth


def _make_interactions(customer: Customer) -> list[Interaction]:
    out: list[Interaction] = []
    n = rng.randint(0, 3)
    today = datetime(2026, 6, 1)
    for _ in range(n):
        ch = rng.choice(["call", "email", "whatsapp", "branch"])
        out.append(Interaction(
            customer=customer, channel=ch,
            type=rng.choice(["service", "cross-sell", "review", "complaint"]),
            notes=rng.choice([
                "Discussed savings options.",
                "Enquired about loan eligibility.",
                "Routine portfolio review.",
                "Raised a card billing query.",
                "Interested in higher FD rates.",
            ]),
            outcome=rng.choice(["resolved", "follow-up", "no-action", "lead"]),
            date=today - timedelta(days=rng.randint(10, 200)),
        ))
    return out


def seed() -> dict:
    """(Re)build the database. Returns a summary dict of row counts."""
    log.info("Building a fresh practice database. First, clearing out any old data...")
    Base.metadata.drop_all(engine)
    init_db()
    log.info(f"Creating {N_CUSTOMERS} pretend customers with realistic accounts and "
             f"transaction histories. This takes a moment...")

    summary = {"customers": 0, "accounts": 0, "transactions": 0,
               "products": len(PRODUCTS), "holdings": 0, "interactions": 0,
               "hot_prospects": 0, "converted": 0}

    with session_scope() as s:
        products = [Product(**p) for p in PRODUCTS]
        s.add_all(products)
        s.flush()  # assign product ids
        product_by_cat: dict[str, list[Product]] = {}
        for p in products:
            product_by_cat.setdefault(p.category, []).append(p)

        for i in range(1, N_CUSTOMERS + 1):
            segment = _pick_segment()
            attrs = _segment_attrs(segment)
            hot = rng.random() < HOT_PROSPECT_FRACTION and attrs["credit"] >= 680
            if hot:
                attrs["credit"] = max(attrs["credit"], rng.randint(700, 780))
                attrs["income"] = max(attrs["income"], 600_000)

            cust = Customer(
                name=fake.name(),
                age=rng.randint(23, 62),
                gender=rng.choice(["Male", "Female"]),
                city=rng.choice(CITIES),
                occupation=rng.choice(OCCUPATIONS),
                annual_income=round(attrs["income"], 2),
                segment=segment,
                relationship_tenure_months=attrs["tenure"],
                credit_score=attrs["credit"],
                risk_profile=rng.choice(RISK_PROFILES),
                email=fake.email(),
                phone=fake.msisdn()[:10],
            )
            s.add(cust)
            s.flush()

            acct_type = rng.choice(["Salary", "Savings"]) if segment == "Mass" else \
                rng.choice(["Savings", "Salary", "Current"])
            acct = Account(
                customer=cust, account_type=acct_type,
                balance=round(attrs["balance"], 2),
                avg_balance_3m=round(attrs["balance"] * rng.uniform(0.7, 1.1), 2),
                opened_at=datetime(2026, 6, 1) - timedelta(days=30 * attrs["tenure"]),
            )
            s.add(acct)
            s.flush()

            txns, emi_ratio, sal_growth = _make_transactions(acct, cust, hot)
            s.add_all(txns)
            summary["transactions"] += len(txns)

            # Holdings — exclude Personal Loan for hot prospects so the
            # cross-sell target is genuinely open.
            owned_cats = set()
            n_hold = rng.randint(0, 3)
            for _ in range(n_hold):
                cat = rng.choice(list(product_by_cat.keys()))
                if hot and cat == "Personal Loan":
                    continue
                if cat in owned_cats:
                    continue
                owned_cats.add(cat)
                prod = rng.choice(product_by_cat[cat])
                s.add(Holding(
                    customer=cust, product=prod, status="active",
                    opened_at=datetime(2026, 6, 1) - timedelta(days=rng.randint(60, 1000)),
                ))
                summary["holdings"] += 1

            interactions = _make_interactions(cust)
            s.add_all(interactions)
            summary["interactions"] += len(interactions)

            # Hidden ML label.
            p_conv = _converted_probability(cust, hot, emi_ratio, sal_growth)
            cust.converted = 1 if rng.random() < p_conv else 0

            summary["customers"] += 1
            summary["accounts"] += 1
            if hot:
                summary["hot_prospects"] += 1
            if cust.converted:
                summary["converted"] += 1

            if i % 200 == 0:
                log.info(f"  ...created {i} of {N_CUSTOMERS} customers so far")

    log.info("Finished building the practice database. Here is what was created:")
    log.info(f"  {summary['customers']} customers, {summary['accounts']} accounts, "
             f"{summary['transactions']} transactions, {summary['products']} products, "
             f"{summary['holdings']} existing product holdings, {summary['interactions']} past interactions.")
    log.info(f"  {summary['hot_prospects']} customers were deliberately made into strong "
             f"loan prospects so the demo has clear, sensible results to find.")
    return summary


if __name__ == "__main__":
    from logging_config import setup_logging
    setup_logging()
    seed()
