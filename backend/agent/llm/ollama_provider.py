"""Ollama provider — local, fully offline. Uses native tool-calling when the
model supports it, otherwise the response is treated as plain text."""
from __future__ import annotations

import json
import uuid
from typing import Any

import requests

from agent.llm.base import HardError, LLMProvider, LLMResponse, ToolCall, TransientError
from config import config


class OllamaProvider(LLMProvider):
    name = "ollama"

    def available(self) -> bool:
        try:
            r = requests.get(f"{config.OLLAMA_BASE_URL}/api/tags", timeout=1.5)
            return r.status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def _to_messages(self, messages: list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            role = m["role"]
            if role in ("system", "user", "assistant"):
                entry: dict[str, Any] = {"role": role, "content": m.get("content") or ""}
                if role == "assistant" and m.get("tool_calls"):
                    entry["tool_calls"] = [
                        {"function": {"name": tc["name"], "arguments": tc["args"]}}
                        for tc in m["tool_calls"]
                    ]
                out.append(entry)
            elif role == "tool":
                content = m["content"]
                out.append({
                    "role": "tool",
                    "content": content if isinstance(content, str) else json.dumps(content),
                })
        return out

    def _to_tools(self, tools: list[dict] | None):
        if not tools:
            return None
        return [
            {"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
            for t in tools
        ]

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": config.OLLAMA_MODEL,
            "messages": self._to_messages(messages),
            "stream": False,
            "options": {"temperature": 0.3},
        }
        ot = self._to_tools(tools)
        if ot:
            payload["tools"] = ot
        try:
            r = requests.post(f"{config.OLLAMA_BASE_URL}/api/chat", json=payload, timeout=120)
        except requests.exceptions.ConnectionError as e:
            raise HardError(f"Ollama unreachable: {e}")
        except requests.exceptions.Timeout as e:
            raise TransientError(f"Ollama timeout: {e}")
        if r.status_code >= 500:
            raise TransientError(f"Ollama {r.status_code}")
        if r.status_code >= 400:
            raise HardError(f"Ollama {r.status_code}: {r.text[:200]}")

        data = r.json()
        msg = data.get("message", {})
        tool_calls: list[ToolCall] = []
        for tc in msg.get("tool_calls", []) or []:
            fn = tc.get("function", {})
            args = fn.get("arguments", {})
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except Exception:  # noqa: BLE001
                    args = {}
            tool_calls.append(ToolCall(id=str(uuid.uuid4())[:8], name=fn.get("name", ""), args=args))
        return LLMResponse(text=msg.get("content") or None, tool_calls=tool_calls, raw=data)
