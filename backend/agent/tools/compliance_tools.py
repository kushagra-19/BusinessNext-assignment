"""compliance_check tool — validate a message against banking comms rules."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from agent.tools.base import Tool
from services.compliance_service import compliance_check


class ComplianceArgs(BaseModel):
    message_text: str = Field(..., description="The drafted message to validate")
    product: str = Field("", description="Product context (optional)")


class ComplianceCheckTool(Tool):
    name = "compliance_check"
    description = (
        "Validate an outbound message against banking compliance rules: no guaranteed-return / "
        "misleading-rate / false-urgency claims, mandatory opt-out line, no raw PII, sane length. "
        "Returns pass/fail with structured violations and a suggested fix. If it fails, revise the "
        "message and re-check."
    )
    args_model = ComplianceArgs

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        return compliance_check(kwargs["message_text"], kwargs.get("product", ""))
