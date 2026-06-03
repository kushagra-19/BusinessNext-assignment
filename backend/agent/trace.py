"""Structured trace events streamed to the UI over SSE.

Every meaningful step in the agent loop becomes one event. The frontend
reduces these into the live reasoning timeline that makes "agentic thinking"
visible.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Optional

from logging_config import get_logger

_log = get_logger("agent.trace")

# Plain-English names for the tools, so logs read like a story instead of code.
_TOOL_FRIENDLY = {
    "query_customers": "search the customer database",
    "get_transactions": "look at a customer's transaction history",
    "score_conversion_propensity": "score how likely a customer is to convert",
    "recommend_products": "find the best products to offer a customer",
    "generate_outreach_message": "write a personalized WhatsApp message",
    "compliance_check": "check a message against banking compliance rules",
}


def _friendly_tool(name: str) -> str:
    return _TOOL_FRIENDLY.get(name, name)


def humanize_event(type_: str, payload: dict[str, Any]) -> tuple[str, str]:
    """Turn a raw trace event into (log_level, human-readable sentence)."""
    p = payload or {}
    if type_ == "plan":
        steps = " → ".join(p.get("steps", []))
        extra = f" Planned steps: {steps}." if steps else ""
        return "info", f"🧭 The agent is planning its approach: {p.get('text','')}.{extra}"
    if type_ == "tool_call":
        tool = p.get("tool", "a tool")
        retry = "🔁 The agent is RE-trying " if p.get("args", {}).get("_retry") else "🔧 The agent decided to "
        args = {k: v for k, v in (p.get("args") or {}).items() if k != "_retry"}
        return "info", f"{retry}{_friendly_tool(tool)} (details: {json.dumps(args, default=str)})."
    if type_ == "observation":
        return "info", f"📊 Result of '{_friendly_tool(p.get('tool',''))}': {p.get('summary','')}"
    if type_ == "decision":
        d = p.get("decision", {})
        chosen = d.get("chosen") or d.get("intent") or json.dumps(d, default=str)[:120]
        reason = d.get("reason", "")
        return "info", f"🤖 The agent made a judgement call — {p.get('question','')}: chose '{chosen}'" + \
            (f" because {reason}." if reason else ".")
    if type_ == "provider_retry":
        return "warning", (f"⏳ The AI provider '{p.get('provider')}' was busy (try #{p.get('attempt')}): "
                           f"{p.get('error','')}. Waiting {p.get('backoff_s')}s and trying again.")
    if type_ == "provider_fallback":
        return "warning", (f"↪️ The AI provider '{p.get('provider')}' could not be used "
                           f"({p.get('error','')}). Switching to the next provider.")
    if type_ == "provider_used":
        return "info", f"🟢 Now using the AI provider '{p.get('provider')}' (try #{p.get('attempt')})."
    if type_ == "provider_skip":
        return "info", f"⚪ Skipping AI provider '{p.get('provider')}' — {p.get('reason','')}."
    if type_ == "error":
        return "error", f"⚠️ {p.get('message','An error occurred.')}"
    if type_ == "final":
        n_cust = len(p.get("customers", []))
        n_msg = len(p.get("messages", []))
        return "info", (f"🎉 The agent finished. It identified {n_cust} customer(s) and drafted "
                        f"{n_msg} message(s). Summary: {str(p.get('answer',''))[:160]}")
    return "info", f"{type_}: {json.dumps(p, default=str)[:160]}"

# Event types:
#   plan        — the agent's outlined approach
#   tool_call   — a tool invocation (name + args)
#   observation — summarized tool result
#   decision    — an LLM Decision Layer micro-decision (§8.1)
#   provider_*  — fallback chain resilience events (§8.2)
#   final       — final structured payload
#   error       — recoverable/terminal error
#   done        — stream terminator


@dataclass
class TraceEvent:
    type: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)
    step: int = 0

    def to_sse(self) -> str:
        # default=str ensures one odd value (e.g. a stray protobuf object) can
        # never crash the whole SSE stream — it degrades to a string instead.
        body = json.dumps(
            {"type": self.type, "step": self.step, "payload": self.payload}, default=str
        )
        return f"data: {body}\n\n"


class TraceEmitter:
    """Collects events and forwards them to an optional sink (e.g. SSE queue)."""

    def __init__(self, sink: Optional[Callable[[TraceEvent], None]] = None) -> None:
        self._sink = sink
        self.events: list[TraceEvent] = []
        self.step = 0

    def emit(self, type_: str, payload: dict[str, Any], advance: bool = False) -> TraceEvent:
        if advance:
            self.step += 1
        ev = TraceEvent(type=type_, payload=payload, step=self.step)
        self.events.append(ev)
        # Mirror every agent step to the backend logs in plain English.
        level, message = humanize_event(type_, payload)
        getattr(_log, level, _log.info)(message)
        if self._sink:
            self._sink(ev)
        return ev

    # Convenience wrappers ------------------------------------------------
    def plan(self, text: str, steps: Optional[list[str]] = None) -> None:
        self.emit("plan", {"text": text, "steps": steps or []}, advance=True)

    def tool_call(self, name: str, args: dict) -> None:
        self.emit("tool_call", {"tool": name, "args": args}, advance=True)

    def observation(self, name: str, summary: str, data: Any = None) -> None:
        self.emit("observation", {"tool": name, "summary": summary, "data": data})

    def decision(self, question: str, decision: dict) -> None:
        self.emit("decision", {"question": question, "decision": decision})

    def final(self, payload: dict) -> None:
        self.emit("final", payload, advance=True)

    def error(self, message: str, recoverable: bool = True) -> None:
        self.emit("error", {"message": message, "recoverable": recoverable})
