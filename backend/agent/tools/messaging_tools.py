"""generate_outreach_message tool — personalized WhatsApp draft (LLM-polished)."""
from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from agent.tools.base import Tool
from services.messaging_service import generate_outreach_message


class GenerateMessageArgs(BaseModel):
    customer_id: int = Field(..., description="Customer id to write to")
    product: str = Field(..., description="Product/category to pitch, e.g. 'Personal Loan'")
    tone: str = Field("friendly", description="Tone: 'friendly' or 'formal'")
    max_length: int = Field(480, description="Max characters (WhatsApp-friendly)")
    language: str = Field("English", description="Message language")


class GenerateOutreachMessageTool(Tool):
    name = "generate_outreach_message"
    description = (
        "Draft a personalized WhatsApp outreach message grounded strictly in the customer's real "
        "facts (tenure, recent activity, product fit). Returns the message plus the exact facts "
        "used, so nothing is fabricated. Always follow with compliance_check."
    )
    args_model = GenerateMessageArgs

    def __init__(self, llm: Optional[Any] = None) -> None:
        self._llm = llm

    def _polish_fn(self):
        """Adapt the LLM provider into a simple text->text polish callable."""
        if self._llm is None:
            return None

        def polish(instruction: str, _facts: dict) -> str:
            resp = self._llm.chat(
                [{"role": "system",
                  "content": "You write concise, compliant bank WhatsApp messages. "
                             "Use only the provided facts. Output ONLY the message text."},
                 {"role": "user", "content": instruction}],
                tools=None,
            )
            return (resp.text or "").strip()

        return polish

    def execute(self, **kwargs: Any) -> dict[str, Any]:
        return generate_outreach_message(
            kwargs["customer_id"],
            kwargs["product"],
            tone=kwargs.get("tone", "friendly"),
            max_length=kwargs.get("max_length", 480),
            language=kwargs.get("language", "English"),
            polish_fn=self._polish_fn(),
        )
