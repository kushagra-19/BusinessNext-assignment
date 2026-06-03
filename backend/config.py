"""Environment-driven configuration.

A single ``Config`` object is imported across the backend. All knobs come
from environment variables (loaded from ``.env`` via python-dotenv) so the
app is configurable without code changes — this is what makes the LLM
provider, scorer and DB swappable per the design.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env sitting next to this file (backend/.env), if present.
_BACKEND_DIR = Path(__file__).resolve().parent
load_dotenv(_BACKEND_DIR / ".env")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


class Config:
    # ── LLM provider ────────────────────────────────────────────────
    LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    LLM_FALLBACK_CHAIN: list[str] = [
        p.strip().lower()
        for p in os.getenv("LLM_FALLBACK_CHAIN", "gemini,groq,ollama").split(",")
        if p.strip()
    ]

    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()

    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "").strip()
    GROQ_MODEL: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()

    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").strip()
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "llama3.1").strip()

    # ── Scoring ─────────────────────────────────────────────────────
    SCORER: str = os.getenv("SCORER", "heuristic").strip().lower()

    # ── Agent runtime ───────────────────────────────────────────────
    MAX_AGENT_STEPS: int = _int("MAX_AGENT_STEPS", 12)
    MAX_LLM_RETRIES: int = _int("MAX_LLM_RETRIES", 2)

    # ── Database ────────────────────────────────────────────────────
    DB_PATH: str = os.getenv("DB_PATH", "rm_copilot.db")

    @property
    def DB_URL(self) -> str:  # noqa: N802 (keep env-style name)
        db_path = Path(self.DB_PATH)
        if not db_path.is_absolute():
            db_path = _BACKEND_DIR / db_path
        return f"sqlite:///{db_path}"

    ML_MODEL_PATH: Path = _BACKEND_DIR / "ml" / "model.pkl"

    # ── Server ──────────────────────────────────────────────────────
    PORT: int = _int("PORT", 5000)
    FLASK_DEBUG: bool = os.getenv("FLASK_DEBUG", "1") not in ("0", "false", "False", "")

    # ── Logging ─────────────────────────────────────────────────────
    # DEBUG = show everything (incl. low-level detail); INFO = normal;
    # WARNING = only problems.
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").strip().upper()
    LOG_DIR: Path = _BACKEND_DIR / "logs"

    def active_provider_available(self) -> bool:
        """Whether at least one real LLM provider is configured."""
        if self.GEMINI_API_KEY:
            return True
        if self.GROQ_API_KEY:
            return True
        return False  # ollama presence is checked lazily at call time


config = Config()
