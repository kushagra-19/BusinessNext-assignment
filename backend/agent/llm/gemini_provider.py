"""Google Gemini provider (default) — function-calling via google-generativeai."""
from __future__ import annotations

import json
import uuid
from typing import Any

from agent.llm.base import HardError, LLMProvider, LLMResponse, ToolCall, TransientError
from config import config

_TRANSIENT_MARKERS = ("rate", "quota", "429", "timeout", "deadline", "503", "500",
                      "unavailable", "overloaded")


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self) -> None:
        self._model = None  # lazy init so importing doesn't require a key

    def available(self) -> bool:
        return bool(config.GEMINI_API_KEY)

    def _ensure_model(self):
        if self._model is not None:
            return
        if not config.GEMINI_API_KEY:
            raise HardError("GEMINI_API_KEY not set")
        import google.generativeai as genai

        genai.configure(api_key=config.GEMINI_API_KEY)
        self._genai = genai
        self._model_name = config.GEMINI_MODEL

    # ── format conversion ────────────────────────────────────────────
    def _to_gemini_contents(self, messages: list[dict]) -> tuple[str | None, list[dict]]:
        system = None
        contents: list[dict] = []
        for m in messages:
            role = m["role"]
            if role == "system":
                system = m["content"]
                continue
            if role == "user":
                contents.append({"role": "user", "parts": [{"text": m["content"]}]})
            elif role == "assistant":
                parts: list[dict] = []
                if m.get("content"):
                    parts.append({"text": m["content"]})
                for tc in m.get("tool_calls", []):
                    parts.append({"function_call": {"name": tc["name"], "args": tc["args"]}})
                contents.append({"role": "model", "parts": parts or [{"text": ""}]})
            elif role == "tool":
                contents.append({
                    "role": "user",
                    "parts": [{"function_response": {
                        "name": m.get("name", "tool"),
                        "response": _as_dict(m["content"]),
                    }}],
                })
        return system, contents

    def _to_gemini_tools(self, tools: list[dict] | None):
        if not tools:
            return None
        return [{
            "function_declarations": [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": _clean_schema(t["parameters"]),
                }
                for t in tools
            ]
        }]

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMResponse:
        self._ensure_model()
        system, contents = self._to_gemini_contents(messages)
        gem_tools = self._to_gemini_tools(tools)
        try:
            model = self._genai.GenerativeModel(
                self._model_name, system_instruction=system, tools=gem_tools,
            )
            resp = model.generate_content(contents)
        except Exception as e:  # noqa: BLE001
            raise _classify(e)

        return self._normalize(resp)

    def _normalize(self, resp: Any) -> LLMResponse:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        try:
            candidates = resp.candidates or []
        except Exception:  # noqa: BLE001
            candidates = []
        for cand in candidates:
            parts = getattr(cand.content, "parts", []) or []
            for p in parts:
                fc = getattr(p, "function_call", None)
                if fc and getattr(fc, "name", None):
                    # Gemini returns args as protobuf composites (MapComposite /
                    # RepeatedComposite). Deep-convert to plain Python so they're
                    # JSON-serializable downstream (trace, tool I/O).
                    try:
                        args = _proto_to_py(fc.args) if fc.args else {}
                    except Exception:  # noqa: BLE001
                        args = {}
                    if not isinstance(args, dict):
                        args = {}
                    tool_calls.append(ToolCall(id=str(uuid.uuid4())[:8], name=fc.name, args=args))
                elif getattr(p, "text", None):
                    text_parts.append(p.text)
        return LLMResponse(text="".join(text_parts) or None, tool_calls=tool_calls, raw=resp)


def _proto_to_py(v: Any) -> Any:
    """Recursively convert protobuf/proto-plus composites to plain Python.

    Gemini function-call args use MapComposite (dict-like) and RepeatedComposite
    (list-like) wrappers that ``json.dumps`` cannot serialize. We normalize them
    into ordinary dicts / lists / scalars.
    """
    if v is None or isinstance(v, (str, bytes, int, float, bool)):
        return v
    if hasattr(v, "items"):  # MapComposite / dict-like
        return {str(k): _proto_to_py(val) for k, val in v.items()}
    try:  # RepeatedComposite / list-like / other iterables
        return [_proto_to_py(x) for x in v]
    except TypeError:
        return str(v)


def _as_dict(content: Any) -> dict:
    if isinstance(content, dict):
        return content
    if isinstance(content, str):
        try:
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except Exception:  # noqa: BLE001
            return {"result": content}
    return {"result": content}


def _clean_schema(schema: dict) -> dict:
    """Gemini rejects some JSON-schema keywords; strip to the supported subset."""
    allowed = {"type", "description", "properties", "items", "enum", "required"}
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for k, v in schema.items():
        if k not in allowed:
            continue
        if k == "properties" and isinstance(v, dict):
            out[k] = {pk: _clean_schema(pv) for pk, pv in v.items()}
        elif k == "items":
            out[k] = _clean_schema(v)
        else:
            out[k] = v
    return out


def _classify(e: Exception):
    msg = str(e).lower()
    if any(m in msg for m in _TRANSIENT_MARKERS):
        return TransientError(str(e))
    if "api key" in msg or "permission" in msg or "invalid" in msg or "auth" in msg:
        return HardError(str(e))
    return TransientError(str(e))
