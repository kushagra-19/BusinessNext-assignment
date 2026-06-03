"""Provider fallback chain + retry/backoff wrapper.

Wraps the configured providers so a single flaky free-tier endpoint never
breaks a demo. For each provider in ``LLM_FALLBACK_CHAIN`` it retries on
transient errors (exponential backoff), then falls through to the next
provider on hard errors / exhausted retries. Each switch/retry is surfaced as
a trace event via the optional ``on_event`` callback.

If the whole chain is exhausted (e.g. fully offline, no keys), it raises
``AllProvidersFailed`` — the orchestrator catches this and runs the
deterministic, still-tool-driven safe plan (see orchestrator), so the
"no hardcoded outputs" guarantee holds even offline.
"""
from __future__ import annotations

import time
from typing import Callable, Optional

from agent.llm.base import (
    HardError,
    LLMProvider,
    LLMResponse,
    ProviderError,
    TransientError,
)
from agent.llm.gemini_provider import GeminiProvider
from agent.llm.groq_provider import GroqProvider
from agent.llm.ollama_provider import OllamaProvider
from config import config
from logging_config import get_logger

log = get_logger("llm")

_PROVIDER_FACTORY: dict[str, Callable[[], LLMProvider]] = {
    "gemini": GeminiProvider,
    "groq": GroqProvider,
    "ollama": OllamaProvider,
}

EventFn = Optional[Callable[[str, dict], None]]


class AllProvidersFailed(ProviderError):
    """Every provider in the chain failed or none are configured."""


def build_provider(name: str) -> Optional[LLMProvider]:
    factory = _PROVIDER_FACTORY.get(name.lower())
    return factory() if factory else None


class FallbackLLM(LLMProvider):
    """Resilient LLM that fans a call across an ordered provider chain."""

    name = "fallback"

    def __init__(self, chain: Optional[list[str]] = None,
                 max_retries: Optional[int] = None,
                 on_event: EventFn = None) -> None:
        # Put the primary LLM_PROVIDER first, then the rest of the chain.
        chain = chain or config.LLM_FALLBACK_CHAIN
        ordered = [config.LLM_PROVIDER] + [c for c in chain if c != config.LLM_PROVIDER]
        self.chain = [c for c in dict.fromkeys(ordered) if c in _PROVIDER_FACTORY]
        self.max_retries = max_retries if max_retries is not None else config.MAX_LLM_RETRIES
        self.on_event = on_event
        self._cache: dict[str, LLMProvider] = {}
        self.last_used: Optional[str] = None

    def _emit(self, kind: str, payload: dict) -> None:
        if self.on_event:
            try:
                self.on_event(kind, payload)
            except Exception:  # noqa: BLE001
                pass

    def _get(self, name: str) -> LLMProvider:
        if name not in self._cache:
            self._cache[name] = build_provider(name)
        return self._cache[name]

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        last_err: Optional[Exception] = None
        n_tools = len(tools) if tools else 0
        for pname in self.chain:
            provider = self._get(pname)
            if provider is None or not provider.available():
                self._emit("provider_skip", {"provider": pname, "reason": "not available/configured"})
                continue
            for attempt in range(self.max_retries + 1):
                try:
                    log.debug(f"Asking the AI provider '{pname}' to think (it can use {n_tools} tools)...")
                    t0 = time.time()
                    resp = provider.chat(messages, tools)
                    took = (time.time() - t0) * 1000
                    self.last_used = pname
                    action = (f"requested a tool ({resp.tool_calls[0].name})"
                              if resp.tool_calls else "wrote a text reply")
                    log.info(f"The AI provider '{pname}' responded in {took:.0f} ms and {action}.")
                    if attempt > 0 or pname != self.chain[0]:
                        self._emit("provider_used", {"provider": pname, "attempt": attempt + 1})
                    return resp
                except TransientError as e:
                    last_err = e
                    backoff = 0.6 * (2 ** attempt)
                    self._emit("provider_retry", {
                        "provider": pname, "attempt": attempt + 1,
                        "error": str(e)[:160], "backoff_s": round(backoff, 2)})
                    if attempt < self.max_retries:
                        time.sleep(backoff)
                    continue
                except HardError as e:
                    last_err = e
                    self._emit("provider_fallback", {"provider": pname, "error": str(e)[:160]})
                    break  # skip to next provider
                except Exception as e:  # noqa: BLE001 — unknown -> treat as transient once
                    last_err = e
                    self._emit("provider_fallback", {"provider": pname, "error": str(e)[:160]})
                    break
        log.error("Every AI provider in the backup chain failed or was unavailable. "
                  f"Last error seen: {last_err}")
        raise AllProvidersFailed(str(last_err) if last_err else "no providers configured")

    def any_available(self) -> bool:
        for pname in self.chain:
            p = self._get(pname)
            if p is not None and p.available():
                return True
        return False
