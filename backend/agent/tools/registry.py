"""Tool registry — registration, JSON-schema export, safe execution.

Tool errors are *caught here* and converted into a structured observation
(``{"error": ...}``) so the agent can reason about and recover from failures
rather than crashing the loop.
"""
from __future__ import annotations

import time
from typing import Any, Optional

from agent.tools.base import Tool
from logging_config import get_logger

log = get_logger("tools")


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def schemas(self) -> list[dict[str, Any]]:
        return [t.json_schema() for t in self._tools.values()]

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        tool = self._tools.get(name)
        if tool is None:
            log.warning(f"The agent asked for a tool called '{name}', but no such tool exists.")
            return {"error": f"unknown tool '{name}'", "available_tools": self.names()}
        t0 = time.time()
        log.debug(f"Running the '{name}' tool with the values: {args}")
        try:
            validated = tool.validate_args(args)
        except Exception as e:  # noqa: BLE001 — validation error becomes an observation
            log.warning(f"The '{name}' tool was given invalid inputs and could not run: {e}")
            return {"error": "invalid arguments", "detail": str(e)[:240]}
        try:
            result = tool.execute(**validated)
            elapsed = round((time.time() - t0) * 1000, 1)
            if isinstance(result, dict):
                result.setdefault("_meta", {})["elapsed_ms"] = elapsed
                if result.get("error"):
                    log.warning(f"The '{name}' tool reported a problem: {result.get('error')} "
                                f"({result.get('detail','')}).")
                else:
                    log.debug(f"The '{name}' tool finished successfully in {elapsed} ms.")
            return result
        except Exception as e:  # noqa: BLE001 — runtime error becomes an observation
            log.error(f"The '{name}' tool crashed unexpectedly: {e}", exc_info=True)
            return {"error": "tool execution failed", "detail": str(e)[:240], "tool": name}


def build_default_registry(llm=None) -> ToolRegistry:
    """Construct the registry with all six tools.

    ``llm`` (a provider) is optional and passed to tools that can use LLM
    polish (messaging). When absent, those tools degrade to deterministic
    grounded behavior.
    """
    from agent.tools.customer_tools import QueryCustomersTool
    from agent.tools.transaction_tools import GetTransactionsTool
    from agent.tools.scoring_tools import ScoreConversionPropensityTool
    from agent.tools.product_tools import RecommendProductsTool
    from agent.tools.messaging_tools import GenerateOutreachMessageTool
    from agent.tools.compliance_tools import ComplianceCheckTool

    reg = ToolRegistry()
    reg.register(QueryCustomersTool())
    reg.register(GetTransactionsTool())
    reg.register(ScoreConversionPropensityTool())
    reg.register(RecommendProductsTool())
    reg.register(GenerateOutreachMessageTool(llm=llm))
    reg.register(ComplianceCheckTool())
    return reg
