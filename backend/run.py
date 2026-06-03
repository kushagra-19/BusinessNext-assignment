"""Dev entrypoint: ``python run.py``."""
from __future__ import annotations

from app import app
from config import config
from logging_config import get_logger

log = get_logger("app")

if __name__ == "__main__":
    # A friendly start-up summary so anyone reading the logs knows the setup.
    log.info("=" * 60)
    log.info("RM Copilot backend is about to go live.")
    log.info(f"  Web address      : http://localhost:{config.PORT}")
    log.info(f"  AI provider      : {config.LLM_PROVIDER} "
             f"(backup order: {', '.join(config.LLM_FALLBACK_CHAIN)})")
    log.info(f"  AI key present   : {'yes' if config.active_provider_available() else 'no (offline mode)'}")
    log.info(f"  Scoring engine   : {config.SCORER}")
    log.info(f"  Max agent steps  : {config.MAX_AGENT_STEPS}")
    log.info("=" * 60)
    # threaded=True so SSE streaming on /api/chat doesn't block other requests.
    app.run(host="0.0.0.0", port=config.PORT, debug=config.FLASK_DEBUG, threaded=True)
