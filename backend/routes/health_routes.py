"""Health / liveness route — also reports the active LLM provider & scorer."""
from __future__ import annotations

from flask import Blueprint, jsonify

from config import config

health_bp = Blueprint("health", __name__, url_prefix="/api")


@health_bp.get("/health")
def health():
    return jsonify({
        "status": "ok",
        "llm_provider": config.LLM_PROVIDER,
        "fallback_chain": config.LLM_FALLBACK_CHAIN,
        "scorer": config.SCORER,
        "llm_configured": config.active_provider_available(),
        "max_agent_steps": config.MAX_AGENT_STEPS,
    })
