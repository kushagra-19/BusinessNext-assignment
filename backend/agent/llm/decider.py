"""LLM Decision Layer.

A lightweight helper used wherever the system would otherwise make a small
hardcoded judgment — choosing between options, disambiguating vague intent,
deciding whether/how to retry, repairing malformed output, or compacting
working memory. Each call uses a tight, low-token prompt and asks for
**structured JSON**, so the decision is cheap, bounded, and *traceable*.

Every decision goes through the same resilient ``FallbackLLM`` and is emitted
as a ``decision`` trace event. If the model can't produce a valid bounded
decision (after one ``repair`` attempt), a conservative coded default applies
as the last resort — never an invented answer.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from agent.llm.base import LLMProvider, LLMResponse


@dataclass
class Choice:
    option: str
    reason: str
    raw: dict = field(default_factory=dict)


@dataclass
class Interpretation:
    intent: str
    needs_clarification: bool
    clarifying_question: Optional[str]
    parameters: dict
    reason: str


@dataclass
class RetryPlan:
    retry: bool
    adjusted_params: dict
    reason: str


def _extract_json(text: str) -> Optional[dict]:
    if not text:
        return None
    # Strip code fences then grab the first {...} block.
    text = re.sub(r"```(json)?", "", text).strip()
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        pass
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:  # noqa: BLE001
            return None
    return None


class Decider:
    def __init__(self, llm: LLMProvider, on_event: Optional[Callable[[str, dict], None]] = None) -> None:
        self.llm = llm
        self.on_event = on_event

    # ── internal helpers ────────────────────────────────────────────
    def _ask_json(self, system: str, user: str) -> Optional[dict]:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            resp: LLMResponse = self.llm.chat(messages, tools=None)
        except Exception:  # noqa: BLE001
            return None
        data = _extract_json(resp.text or "")
        if data is None and resp.text:
            # one repair attempt
            data = self.repair(resp.text, schema_hint="valid JSON object", error="not parseable JSON")
        return data

    def _trace(self, question: str, decision: dict) -> None:
        if self.on_event:
            try:
                self.on_event("decision", {"question": question, "decision": decision})
            except Exception:  # noqa: BLE001
                pass

    # ── public API ───────────────────────────────────────────────────
    def choose(self, question: str, options: list[str], context: str = "") -> Choice:
        """Pick exactly one of ``options`` with a one-line reason."""
        if len(options) == 1:
            return Choice(option=options[0], reason="only option")
        sys = ("You are a precise decision module for a banking RM copilot. "
               "Choose exactly ONE option. Respond ONLY with JSON: "
               '{"option": "<one of the options verbatim>", "reason": "<short>"}')
        usr = f"Question: {question}\nOptions: {options}\nContext: {context}"
        data = self._ask_json(sys, usr) or {}
        opt = data.get("option")
        if opt not in options:
            # last-resort coded default: first option
            opt, reason = options[0], "fallback: defaulted to first option"
            data = {"option": opt, "reason": reason}
        choice = Choice(option=opt, reason=data.get("reason", ""), raw=data)
        self._trace(question, {"chosen": choice.option, "reason": choice.reason})
        return choice

    def disambiguate(self, query: str, context: str = "") -> Interpretation:
        """Resolve vague RM intent, or flag that a clarifying question is needed."""
        sys = ("You interpret a banking Relationship Manager's request for an autonomous agent that "
               "has tools to search customers, score them, and draft messages.\n"
               "BIAS STRONGLY TOWARD ACTION: the agent can pick sensible defaults itself (high-value "
               "= high income + good credit; surface the top ~5-8). Set needs_clarification=true ONLY "
               "if you cannot even infer a product or an objective from the request — NOT merely "
               "because exact thresholds are unspecified. A request like 'find high-value customers "
               "likely to convert for a personal loan and message them' is COMPLETE: do not ask.\n"
               "Respond ONLY with JSON: "
               '{"intent": "<concise restatement>", "needs_clarification": <bool>, '
               '"clarifying_question": "<question or null>", '
               '"parameters": {"product": "<e.g. Personal Loan|any>", "segment": "<Mass|Affluent|HNI|any>", '
               '"objective": "<acquire|cross_sell|retention|recommend|message>"}, "reason": "<short>"}')
        usr = f"Request: {query}\nContext: {context}"
        data = self._ask_json(sys, usr) or {}
        interp = Interpretation(
            intent=data.get("intent", query),
            needs_clarification=bool(data.get("needs_clarification", False)),
            clarifying_question=data.get("clarifying_question"),
            parameters=data.get("parameters", {}) or {},
            reason=data.get("reason", ""),
        )
        self._trace(f"interpret intent: {query}", {
            "intent": interp.intent, "params": interp.parameters,
            "needs_clarification": interp.needs_clarification})
        return interp

    def should_retry(self, failure: str, attempt: int, context: str = "") -> RetryPlan:
        """Decide whether/how to retry after empty results or a tool error."""
        sys = ("A tool call in a banking agent failed or returned too little. Decide whether to retry "
               "with adjusted parameters. Respond ONLY with JSON: "
               '{"retry": <bool>, "adjusted_params": {<param>: <value>}, "reason": "<short>"}')
        usr = f"Failure/observation: {failure}\nAttempt #: {attempt}\nContext: {context}"
        data = self._ask_json(sys, usr) or {}
        plan = RetryPlan(
            retry=bool(data.get("retry", attempt < 2)),
            adjusted_params=data.get("adjusted_params", {}) or {},
            reason=data.get("reason", "fallback retry policy"),
        )
        self._trace(f"retry decision (attempt {attempt})", {
            "retry": plan.retry, "adjusted_params": plan.adjusted_params, "reason": plan.reason})
        return plan

    def repair(self, bad_output: str, schema_hint: str, error: str) -> Optional[dict]:
        """Re-ask the model to correct malformed JSON against a schema hint."""
        sys = ("Fix the following into a single valid JSON object that matches the schema. "
               "Respond ONLY with the corrected JSON, nothing else.")
        usr = f"Schema: {schema_hint}\nError: {error}\nBad output:\n{bad_output}"
        messages = [{"role": "system", "content": sys}, {"role": "user", "content": usr}]
        try:
            resp = self.llm.chat(messages, tools=None)
        except Exception:  # noqa: BLE001
            return None
        return _extract_json(resp.text or "")

    def summarize(self, text: str, max_tokens: int = 200) -> str:
        """Semantic compaction of working memory / long observations."""
        if len(text) < 600:
            return text
        sys = ("Summarize for an agent's working memory. Keep salient customer ids, scores, product "
               "names, decisions. Be terse. No preamble.")
        usr = f"Limit ~{max_tokens} tokens.\n\n{text}"
        messages = [{"role": "system", "content": sys}, {"role": "user", "content": usr}]
        try:
            resp = self.llm.chat(messages, tools=None)
            return (resp.text or text)[: max_tokens * 6]
        except Exception:  # noqa: BLE001
            return text[: max_tokens * 6]  # coded fallback: naive truncation
