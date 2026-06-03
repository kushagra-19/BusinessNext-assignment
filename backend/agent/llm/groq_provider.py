"""Groq provider — OpenAI-compatible function calling (Llama 3.3 70B)."""
from __future__ import annotations

import json
import uuid
from typing import Any

from agent.llm.base import HardError, LLMProvider, LLMResponse, ToolCall, TransientError
from config import config

_TRANSIENT = ("rate", "quota", "429", "timeout", "503", "500", "overload", "unavailable")


class GroqProvider(LLMProvider):
    name = "groq"

    def __init__(self) -> None:
        self._client = None

    def available(self) -> bool:
        return bool(config.GROQ_API_KEY)

    def _ensure(self):
        if self._client is not None:
            return
        if not config.GROQ_API_KEY:
            raise HardError("GROQ_API_KEY not set")
        from groq import Groq

        self._client = Groq(api_key=config.GROQ_API_KEY)

    def _to_openai_messages(self, messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            role = m["role"]
            if role in ("system", "user"):
                out.append({"role": role, "content": m["content"]})
            elif role == "assistant":
                entry: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
                if m.get("tool_calls"):
                    entry["tool_calls"] = [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {"name": tc["name"], "arguments": json.dumps(tc["args"])},
                        }
                        for tc in m["tool_calls"]
                    ]
                out.append(entry)
            elif role == "tool":
                content = m["content"]
                out.append({
                    "role": "tool",
                    "tool_call_id": m.get("tool_call_id", "0"),
                    "name": m.get("name", "tool"),
                    "content": content if isinstance(content, str) else json.dumps(content),
                })
        return out

    def _to_openai_tools(self, tools: list[dict] | None):
        if not tools:
            return None
        return [
            {"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
            for t in tools
        ]

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        self._ensure()
        kwargs: dict[str, Any] = {
            "model": config.GROQ_MODEL,
            "messages": self._to_openai_messages(messages),
            "temperature": 0.3,
        }
        oai_tools = self._to_openai_tools(tools)
        if oai_tools:
            kwargs["tools"] = oai_tools
            kwargs["tool_choice"] = "auto"
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except Exception as e:  # noqa: BLE001
            raise _classify(e)

        choice = resp.choices[0].message
        tool_calls: list[ToolCall] = []
        for tc in (choice.tool_calls or []):
            try:
                args = json.loads(tc.function.arguments or "{}")
            except Exception:  # noqa: BLE001
                args = {}
            tool_calls.append(ToolCall(id=tc.id or str(uuid.uuid4())[:8],
                                       name=tc.function.name, args=args))
        return LLMResponse(text=choice.content, tool_calls=tool_calls, raw=resp)


def _classify(e: Exception):
    msg = str(e).lower()
    if any(m in msg for m in _TRANSIENT):
        return TransientError(str(e))
    if "api key" in msg or "auth" in msg or "401" in msg or "permission" in msg:
        return HardError(str(e))
    return TransientError(str(e))
