"""LLM provider abstraction.

Defines the provider-agnostic shapes the orchestrator works with. Each
concrete provider converts our common ``messages`` + ``tools`` into its SDK's
format and normalizes the reply back into ``LLMResponse``.

Common shapes
-------------
Message (dict):
    {"role": "system"|"user"|"assistant"|"tool",
     "content": str,
     "tool_calls": [{"id", "name", "args"}]?,   # assistant turn
     "tool_call_id": str?, "name": str?}          # tool result turn

Tool schema (dict): JSON-schema function spec
    {"name", "description", "parameters": {<json schema>}}
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class LLMResponse:
    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    raw: Any = None

    @property
    def wants_tool(self) -> bool:
        return bool(self.tool_calls)


class ProviderError(Exception):
    """Base class for provider failures."""


class TransientError(ProviderError):
    """Rate-limit / timeout / 5xx — worth retrying the same provider."""


class HardError(ProviderError):
    """Auth / bad-request / unsupported — skip to the next provider."""


class LLMProvider(ABC):
    name: str = "base"

    @abstractmethod
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        """One turn. May return text, tool_calls, or both."""

    def available(self) -> bool:
        """Whether this provider is configured/reachable. Cheap check."""
        return True
