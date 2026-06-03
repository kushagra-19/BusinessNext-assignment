"""Pytest fixtures — ensure a seeded DB exists before the suite runs."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

# Make ``backend/`` importable when pytest is run from the repo root.
BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    """Seed a small DB once for the whole session if one isn't present."""
    from config import config
    db_file = Path(config.DB_URL.replace("sqlite:///", ""))
    if not db_file.exists() or db_file.stat().st_size < 1000:
        from db.seed import seed
        seed()
    yield
