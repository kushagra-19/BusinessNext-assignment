"""SQLAlchemy models package.

Exposes the declarative ``Base`` and all ORM entities so callers can do
``from models import Customer, Account, ...``.
"""
from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base shared by every model."""


# Import models after Base is defined so they register on Base.metadata.
from models.customer import Customer  # noqa: E402
from models.account import Account  # noqa: E402
from models.transaction import Transaction  # noqa: E402
from models.product import Product  # noqa: E402
from models.holding import Holding  # noqa: E402
from models.interaction import Interaction  # noqa: E402

__all__ = [
    "Base",
    "Customer",
    "Account",
    "Transaction",
    "Product",
    "Holding",
    "Interaction",
]
