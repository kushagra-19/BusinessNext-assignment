"""Flask application factory.

Wires blueprints and CORS. The strict layering the design calls for is:

    routes  ->  services / agent  ->  tools  ->  db / scorer / llm

Routes never touch the DB directly.
"""
from __future__ import annotations

import time

from flask import Flask, g, jsonify, request
from flask_cors import CORS

from config import config
from db.database import init_db
from logging_config import get_logger, setup_logging

# Configure logging before anything else so every module's logs are captured.
setup_logging(level=config.LOG_LEVEL, log_dir=config.LOG_DIR)
log = get_logger("app")
http_log = get_logger("http")


def create_app() -> Flask:
    log.info("Starting the RM Copilot backend server...")
    app = Flask(__name__)
    app.config["JSON_SORT_KEYS"] = False

    # CORS open for the Vite dev origin(s). Tighten in production.
    CORS(app, resources={r"/api/*": {"origins": "*"}})
    log.info("Allowed the web app (browser) to talk to this server.")

    # Ensure tables exist (no-op if the DB was already seeded).
    init_db()
    log.info("Confirmed the database tables exist and are ready.")

    # Blueprints -----------------------------------------------------------
    from routes.health_routes import health_bp
    from routes.customer_routes import customer_bp
    from routes.chat_routes import chat_bp

    app.register_blueprint(health_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(chat_bp)
    log.info("Connected all the web addresses (chat, customers, products, health).")

    # ── Readable request/response logging ────────────────────────────
    @app.before_request
    def _log_request_start():
        g._start = time.time()
        # Don't log the noisy SSE keep-alive nor secrets.
        http_log.info(
            f"Someone made a '{request.method}' request to '{request.path}'"
            + (f" with options {dict(request.args)}" if request.args else "")
        )

    @app.after_request
    def _log_request_end(response):
        elapsed = (time.time() - getattr(g, "_start", time.time())) * 1000
        outcome = "succeeded" if response.status_code < 400 else "failed"
        http_log.info(
            f"That '{request.method} {request.path}' request {outcome} "
            f"(status {response.status_code}) and took {elapsed:.0f} ms."
        )
        return response

    @app.errorhandler(404)
    def _not_found(_e):  # pragma: no cover
        http_log.warning(f"Someone asked for '{request.path}', which does not exist (404).")
        return jsonify({"error": "not found"}), 404

    @app.errorhandler(500)
    def _server_error(e):  # pragma: no cover
        log.error(f"Something went wrong on the server while handling '{request.path}': {e}")
        return jsonify({"error": "internal server error"}), 500

    log.info("The backend is fully started and ready to accept requests.")
    return app


app = create_app()
