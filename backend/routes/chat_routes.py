"""POST /api/chat — runs the agent and streams trace events via SSE.

The route owns no business logic: it builds a per-request TraceEmitter whose
sink pushes events onto a queue, runs the Orchestrator on a worker thread, and
relays queued events to the client as Server-Sent Events.
"""
from __future__ import annotations

import json
import queue
import threading
import uuid

from flask import Blueprint, Response, request, stream_with_context

from agent.orchestrator import Orchestrator
from agent.session import build_working_memory_summary, store
from agent.trace import TraceEmitter, TraceEvent
from logging_config import get_logger

log = get_logger("agent")

chat_bp = Blueprint("chat", __name__, url_prefix="/api")


@chat_bp.post("/chat")
def chat():
    body = request.get_json(silent=True) or {}
    message = (body.get("message") or "").strip()
    conversation_id = body.get("conversation_id") or str(uuid.uuid4())
    if not message:
        return {"error": "message is required"}, 400

    is_followup = bool(store.get(conversation_id).history)
    log.info(f"Chat started on conversation '{conversation_id}' "
             f"({'a follow-up in an existing chat' if is_followup else 'a brand new chat'}).")

    session = store.get(conversation_id)
    event_q: "queue.Queue[TraceEvent | None]" = queue.Queue()

    emitter = TraceEmitter(sink=lambda ev: event_q.put(ev))

    def worker() -> None:
        try:
            orch = Orchestrator(emitter)
            payload = orch.run(message, list(session.history), session.working_memory_summary or None)
            session.add_user(message)
            session.add_assistant(payload.get("answer", ""))
            session.last_payload = payload
            session.working_memory_summary = build_working_memory_summary(payload, orch.decider)
            log.info(f"Chat on conversation '{conversation_id}' is complete; "
                     f"the conversation now remembers {len(session.history)} message(s).")
        except Exception as e:  # noqa: BLE001
            log.error(f"The chat on conversation '{conversation_id}' failed unexpectedly: {e}",
                      exc_info=True)
            emitter.error(f"Unexpected error: {e}", recoverable=False)
        finally:
            event_q.put(None)  # sentinel -> end of stream

    threading.Thread(target=worker, daemon=True).start()

    @stream_with_context
    def generate():
        # Initial handshake so the client gets the conversation id immediately.
        yield f"data: {json.dumps({'type': 'open', 'payload': {'conversation_id': conversation_id}})}\n\n"
        while True:
            ev = event_q.get()
            if ev is None:
                yield f"data: {json.dumps({'type': 'done', 'payload': {}})}\n\n"
                break
            yield ev.to_sse()

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                             "Connection": "keep-alive"})


@chat_bp.post("/chat/reset")
def reset():
    body = request.get_json(silent=True) or {}
    cid = body.get("conversation_id")
    if cid:
        store.reset(cid)
    return {"status": "reset", "conversation_id": cid}
