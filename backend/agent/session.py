"""Server-side conversation state.

In-memory store keyed by ``conversation_id`` holding the message history and a
compact working-memory summary (last result set). This enables follow-ups
("only the top 5", "make #3 formal") to operate on prior results.

Documented production swap: back this with SQLite/Redis for durability.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Session:
    conversation_id: str
    history: list[dict] = field(default_factory=list)   # role/content turns (no tool noise)
    last_payload: dict[str, Any] = field(default_factory=dict)
    working_memory_summary: str = ""

    def add_user(self, text: str) -> None:
        self.history.append({"role": "user", "content": text})

    def add_assistant(self, text: str) -> None:
        self.history.append({"role": "assistant", "content": text})
        # Bound history length to control tokens.
        if len(self.history) > 16:
            self.history = self.history[-16:]


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sessions: dict[str, Session] = {}

    def get(self, conversation_id: str) -> Session:
        with self._lock:
            if conversation_id not in self._sessions:
                self._sessions[conversation_id] = Session(conversation_id=conversation_id)
            return self._sessions[conversation_id]

    def reset(self, conversation_id: str) -> None:
        with self._lock:
            self._sessions.pop(conversation_id, None)


# Module-level singleton.
store = SessionStore()


def build_working_memory_summary(payload: dict, decider=None) -> str:
    """Compact the last result set into a short context string.

    Uses ``decider.summarize()`` (semantic) when available, else a terse
    deterministic digest.
    """
    customers = payload.get("customers", [])[:8]
    msgs = payload.get("messages", [])
    lines = []
    for c in customers:
        bits = [f"#{c.get('id')} {c.get('name')}"]
        if c.get("score") is not None:
            bits.append(f"score={c.get('score')}({c.get('band')})")
        if c.get("product"):
            bits.append(f"for {c.get('product')}")
        lines.append(" ".join(bits))
    digest = "Last working set:\n" + "\n".join(lines) if lines else ""
    if msgs:
        digest += f"\nDrafted {len(msgs)} message(s) for: " + \
                  ", ".join(str(m.get("customer_name")) for m in msgs)
    if decider is not None and len(digest) > 600:
        return decider.summarize(digest, max_tokens=180)
    return digest
