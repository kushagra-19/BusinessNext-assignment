"""Tool abstraction.

Every tool declares a Pydantic input model (its contract), a description for
the LLM, and an ``execute`` that wraps a service-layer call. ``json_schema()``
exports the OpenAI/Gemini-style function spec the providers consume.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Type

from pydantic import BaseModel


class Tool(ABC):
    name: str
    description: str
    args_model: Type[BaseModel]

    @abstractmethod
    def execute(self, **kwargs: Any) -> dict[str, Any]:
        """Run the tool. Implementations should never raise for *expected*
        empty results — they return a structured payload the agent can reason
        over. Unexpected exceptions are caught by the registry."""

    def json_schema(self) -> dict[str, Any]:
        params = _to_function_parameters(self.args_model)
        return {
            "name": self.name,
            "description": self.description,
            "parameters": params,
        }

    def validate_args(self, args: dict[str, Any]) -> dict[str, Any]:
        model = self.args_model(**(args or {}))
        return model.model_dump(exclude_none=True)


def _to_function_parameters(model: Type[BaseModel]) -> dict[str, Any]:
    """Convert a Pydantic model to a clean JSON-schema ``parameters`` object."""
    schema = model.model_json_schema()
    props = schema.get("properties", {})
    cleaned: dict[str, Any] = {}
    for name, spec in props.items():
        cleaned[name] = _clean_prop(spec)
    return {
        "type": "object",
        "properties": cleaned,
        "required": schema.get("required", []),
    }


def _clean_prop(spec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    # Resolve anyOf (Optional[X]) to the first non-null type.
    if "anyOf" in spec:
        non_null = [s for s in spec["anyOf"] if s.get("type") != "null"]
        if non_null:
            spec = {**non_null[0], **{k: v for k, v in spec.items() if k in ("description",)}}
    for key in ("type", "description", "enum"):
        if key in spec:
            out[key] = spec[key]
    if spec.get("type") == "array" and "items" in spec:
        out["items"] = _clean_prop(spec["items"])
    out.setdefault("type", "string")
    return out
