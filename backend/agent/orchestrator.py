"""The agent core: Plan -> Act -> Observe -> Reason -> (repeat) -> Synthesize.

Implemented as an LLM function-calling loop over the tool registry, wrapped in
the resilient FallbackLLM and assisted by the LLM Decision Layer at every gap
point (disambiguation, empty-result retry, tool defaults). Every step emits a
structured trace event.

If no LLM provider is reachable at all, ``_deterministic_plan`` runs — it still
drives the *real tools* (query -> score -> recommend -> generate -> compliance)
for the primary use case, so outputs are never hardcoded even offline.
"""
from __future__ import annotations

import json
from typing import Any, Optional

from agent.llm.decider import Decider
from agent.llm.fallback import AllProvidersFailed, FallbackLLM
from agent.prompts import SYSTEM_PROMPT, build_messages
from agent.tools.registry import ToolRegistry, build_default_registry
from agent.trace import TraceEmitter
from config import config
from logging_config import get_logger

log = get_logger("agent")


class ResultCollector:
    """Accumulates structured artifacts from tool observations for the final UI payload."""

    def __init__(self) -> None:
        self.customers: dict[int, dict] = {}
        self.scores: list[dict] = []
        self.recommendations: list[dict] = []
        self.messages: list[dict] = []
        self.compliance: list[dict] = []

    def ingest(self, tool: str, result: dict) -> None:
        if not isinstance(result, dict) or result.get("error"):
            return
        if tool == "query_customers":
            for c in result.get("customers", []):
                self.customers.setdefault(c["id"], {}).update(c)
        elif tool == "score_conversion_propensity":
            cid = result.get("customer_id")
            self.scores.append(result)
            if cid is not None:
                self.customers.setdefault(cid, {"id": cid})
                self.customers[cid].update({
                    "name": result.get("customer_name"),
                    "score": result.get("score"),
                    "band": result.get("band"),
                    "product": result.get("product_category"),
                    "factors": result.get("factors", []),
                })
        elif tool == "recommend_products":
            self.recommendations.append(result)
        elif tool == "generate_outreach_message":
            self.messages.append(result)
        elif tool == "compliance_check":
            self.compliance.append(result)

    def attach_compliance_to_messages(self) -> None:
        """Best-effort pairing of the latest compliance result onto each message."""
        for msg in self.messages:
            if "compliance" in msg:
                continue
            for chk in reversed(self.compliance):
                if chk.get("product", "") in (msg.get("product", ""), "") or True:
                    msg["compliance"] = {"pass": chk["pass"], "violations": chk["violations"],
                                         "suggested_fix": chk.get("suggested_fix", "")}
                    break

    def to_payload(self) -> dict[str, Any]:
        self.attach_compliance_to_messages()
        ranked = sorted(
            self.customers.values(),
            key=lambda c: (c.get("score") is not None, c.get("score", -1)),
            reverse=True,
        )
        return {
            "customers": ranked,
            "scores": self.scores,
            "recommendations": self.recommendations,
            "messages": self.messages,
            "compliance": self.compliance,
        }


def _summarize_observation(tool: str, result: dict) -> str:
    """Short human-readable summary of a tool result for the trace."""
    if not isinstance(result, dict):
        return str(result)[:200]
    if result.get("error"):
        return f"⚠ {result['error']}: {result.get('detail','')}"[:200]
    if tool == "query_customers":
        n = result.get("count", 0)
        names = ", ".join(c["name"] for c in result.get("customers", [])[:3])
        return f"Found {n} matching customers. Top of the list: {names}{'…' if n > 3 else ''}."
    if tool == "get_transactions":
        a = result.get("aggregates", {})
        trend = a.get("salary_trend_pct", 0) or 0
        trend_word = "rising" if trend > 3 else "falling" if trend < -3 else "steady"
        emi = a.get("emi_to_income_ratio", 0) or 0
        emi_word = "heavy" if emi > 0.4 else "light" if emi < 0.15 else "moderate"
        bits = [f"Reviewed {result.get('count', 0)} recent transactions",
                f"income looks {trend_word}",
                f"{emi_word} existing loan repayments"]
        if a.get("loan_intent_signal"):
            bits.append("signs of an upcoming big expense")
        if a.get("idle_balance_flag"):
            bits.append("a large unused balance sitting idle")
        return "; ".join(bits) + "."
    if tool == "score_conversion_propensity":
        top = (result.get("factors") or [{}])[0].get("explanation", "")
        return (f"{result.get('customer_name')} scored {result.get('score')} out of 100 "
                f"({result.get('band')} likelihood). Biggest reason: {top}")
    if tool == "recommend_products":
        recs = result.get("recommendations", [])
        top = recs[0] if recs else {}
        return (f"Best product for {result.get('customer_name')}: {top.get('product')} "
                f"({top.get('band')} likelihood).")
    if tool == "generate_outreach_message":
        how = "written by the AI" if result.get("generated_by") == "llm" else "from a safe template"
        return f"Drafted a WhatsApp message for {result.get('customer_name')} ({how})."
    if tool == "compliance_check":
        if result.get("pass"):
            return "The message passed all compliance checks."
        return (f"The message failed compliance — {len(result.get('violations', []))} issue(s) to fix.")
    return json.dumps(result)[:200]


# Tools that operate on a single customer_id — subject to ID grounding.
_CUSTOMER_TOOLS = {
    "get_transactions", "score_conversion_propensity",
    "generate_outreach_message", "recommend_products",
}


class Orchestrator:
    def __init__(self, emitter: TraceEmitter, registry: Optional[ToolRegistry] = None) -> None:
        self.emitter = emitter
        self.llm = FallbackLLM(on_event=lambda k, p: emitter.emit(k, p))
        self.decider = Decider(self.llm, on_event=lambda k, p: emitter.emit(k, p))
        self.registry = registry or build_default_registry(llm=self.llm)
        self.collector = ResultCollector()
        # Grounding: the real customer ids returned by query_customers, and a
        # consistent remap for any hallucinated id the model invents.
        self.known_customer_ids: list[int] = []
        self._id_remap: dict[int, int] = {}

    # ── main entry ───────────────────────────────────────────────────
    def run(self, user_message: str, history: list[dict],
            working_memory_summary: Optional[str] = None) -> dict[str, Any]:
        """Run one RM turn. Returns the final structured payload."""
        log.info(f"The agent received a new request from the RM: \"{user_message}\"")
        if not self.llm.any_available():
            log.warning("No AI provider is reachable — falling back to the offline, rule-based plan "
                        "(it still uses the real tools, so results stay data-driven).")
            self.emitter.emit("provider_skip",
                              {"provider": "all", "reason": "no LLM configured — running offline deterministic plan"})
            return self._deterministic_plan(user_message)
        log.info("At least one AI provider is available — using full conversational agent mode.")

        # 1) Disambiguate intent (LLM Decision Layer).
        interp = self.decider.disambiguate(user_message, context=working_memory_summary or "")
        if interp.needs_clarification and interp.clarifying_question:
            self.emitter.plan(f"Need clarification: {interp.clarifying_question}")
            self.emitter.final({"clarification": interp.clarifying_question,
                                **self.collector.to_payload(),
                                "answer": interp.clarifying_question})
            return {"answer": interp.clarifying_question, "needs_clarification": True,
                    **self.collector.to_payload()}

        self.emitter.plan(
            f"Interpreted as: {interp.intent}",
            steps=["Shortlist candidates", "Read transaction behavior", "Score propensity",
                   "Draft outreach", "Compliance-check"],
        )

        # 2) Function-calling loop.
        history = history + [{"role": "user", "content": user_message}]
        messages = build_messages(SYSTEM_PROMPT, history, working_memory_summary)
        tools = self.registry.schemas()

        final_text = ""
        for step in range(config.MAX_AGENT_STEPS):
            try:
                resp = self.llm.chat(messages, tools)
            except AllProvidersFailed:
                self.emitter.error("All LLM providers failed mid-run — switching to deterministic plan.",
                                   recoverable=True)
                return self._deterministic_plan(user_message)

            if resp.wants_tool:
                # Record the assistant tool-call turn.
                messages.append({
                    "role": "assistant",
                    "content": resp.text or "",
                    "tool_calls": [{"id": tc.id, "name": tc.name, "args": tc.args}
                                   for tc in resp.tool_calls],
                })
                for tc in resp.tool_calls:
                    self._run_tool(tc.id, tc.name, tc.args, messages, step)
                continue

            # No tool call -> final answer.
            log.info(f"The agent has gathered enough information after {step + 1} step(s) "
                     f"and is writing its final answer.")
            final_text = resp.text or ""
            break
        else:
            log.warning(f"The agent hit its safety limit of {config.MAX_AGENT_STEPS} steps "
                        f"and stopped to avoid looping.")
            self.emitter.error(f"Reached max steps ({config.MAX_AGENT_STEPS}).", recoverable=True)

        payload = self.collector.to_payload()
        payload["answer"] = final_text or self._fallback_answer(payload)
        self.emitter.final(payload)
        return payload

    # ── tool execution + empty-result retry (Decision Layer) ──────────
    def _run_tool(self, call_id: str, name: str, args: dict, messages: list[dict], step: int) -> None:
        # Grounding guardrail: stop the model from acting on an invented id.
        args = self._ground_customer_id(name, args)

        self.emitter.tool_call(name, args)
        result = self.registry.execute(name, args)

        # Remember the real customer ids so later calls can be grounded.
        if name == "query_customers" and isinstance(result, dict):
            for c in result.get("customers", []):
                if c.get("id") not in self.known_customer_ids:
                    self.known_customer_ids.append(c["id"])

        # Empty/insufficient results -> let the Decision Layer decide a retry.
        if self._looks_empty(name, result):
            plan = self.decider.should_retry(
                failure=f"{name} returned no/too-few results with args {args}",
                attempt=1, context="Relax filters sensibly (e.g. lower min_income/min_credit_score).")
            if plan.retry and plan.adjusted_params:
                merged = {**args, **plan.adjusted_params}
                self.emitter.tool_call(name, {"_retry": True, **merged})
                retry_result = self.registry.execute(name, merged)
                if not self._looks_empty(name, retry_result):
                    result = retry_result
                    args = merged

            # Coded last-resort: if it's STILL empty (e.g. the model picked
            # mutually-exclusive filters), forcibly loosen the query so the
            # agent never proceeds on an empty set. Keeps the demo robust
            # without hardcoding any customer data.
            if name == "query_customers" and self._looks_empty(name, result):
                loosened = {k: v for k, v in args.items()
                            if k in ("min_credit_score", "excludes_product", "holds_product", "segment")}
                loosened.setdefault("limit", max(args.get("limit", 10), 10))
                log.warning("The customer search still returned nobody; automatically dropping the "
                            f"tightest filters and trying once more with: {loosened}")
                self.emitter.tool_call(name, {"_retry": True, **loosened})
                retry_result = self.registry.execute(name, loosened)
                if not self._looks_empty(name, retry_result):
                    result = retry_result
                    args = loosened

        self.collector.ingest(name, result)
        self.emitter.observation(name, _summarize_observation(name, result), data=result)
        messages.append({
            "role": "tool", "tool_call_id": call_id, "name": name,
            "content": json.dumps(_compact(result), default=str),
        })

    def _ground_customer_id(self, name: str, args: dict) -> dict:
        """Prevent the model from acting on an invented customer id.

        If a customer-targeting tool is called with an id that the model never
        saw from query_customers AND that does not exist in the database, it's a
        hallucination — we consistently remap it to a real shortlisted customer
        (the same fake id always maps to the same real one, so a tool *chain*
        stays coherent, and distinct fake ids map to distinct real customers).
        A real, specific id (e.g. "customer #1042" the RM named) is left alone.
        """
        if name not in _CUSTOMER_TOOLS or not self.known_customer_ids:
            return args
        cid = args.get("customer_id")
        if cid is None or cid in self.known_customer_ids:
            return args

        from services.customer_service import get_customer_record
        if get_customer_record(cid) is not None:
            return args  # a valid, real id the RM/model deliberately chose

        # Hallucinated id -> remap to a real shortlisted customer.
        if cid in self._id_remap:
            real = self._id_remap[cid]
        else:
            unused = [i for i in self.known_customer_ids if i not in self._id_remap.values()]
            real = unused[0] if unused else self.known_customer_ids[0]
            self._id_remap[cid] = real

        log.warning(f"The agent referenced customer #{cid}, which does not exist. "
                    f"Correcting it to a real shortlisted customer, #{real}, so the work stays grounded.")
        self.emitter.decision(
            f"customer #{cid} is not a real customer",
            {"chosen": f"use real shortlisted customer #{real}",
             "reason": "the referenced id was not returned by the customer search and does not exist"})
        return {**args, "customer_id": real}

    @staticmethod
    def _looks_empty(name: str, result: dict) -> bool:
        if not isinstance(result, dict) or result.get("error"):
            return False  # errors handled as observations, not "empty"
        if name == "query_customers":
            return result.get("count", 0) == 0
        if name == "recommend_products":
            return len(result.get("recommendations", [])) == 0
        return False

    def _fallback_answer(self, payload: dict) -> str:
        n = len(payload.get("customers", []))
        m = len(payload.get("messages", []))
        if n == 0:
            return "I couldn't find matching customers. Try widening the criteria."
        return (f"Identified {n} candidate customer(s) and drafted {m} compliance-checked "
                f"message(s). See the results panel for scores and reasons.")

    # ── offline deterministic plan (still tool-driven) ────────────────
    def _deterministic_plan(self, user_message: str) -> dict[str, Any]:
        """Last-resort plan when no LLM is reachable. No LLM, but real tools only —
        the orchestration is fixed, the *data* still comes from tools. Branches by
        intent so the next-best-offer use case also works offline."""
        # Use a template-only registry: no LLM polish attempts (keeps it fast and
        # avoids hammering a provider that just failed).
        reg = build_default_registry(llm=None)

        # Branch A — single-customer "recommend / next best product for #N".
        named_id = self._extract_customer_id(user_message)
        if named_id is not None and self._looks_like_nbo(user_message):
            return self._deterministic_nbo(reg, named_id)

        # Branch B — acquisition: "find high-value customers for <product> & message them".
        return self._deterministic_acquisition(reg, user_message)

    def _deterministic_nbo(self, reg, customer_id: int) -> dict[str, Any]:
        self.emitter.plan(
            f"Offline deterministic plan (no LLM): next-best-offer for customer #{customer_id}.",
            steps=["recommend_products"],
        )
        self.emitter.tool_call("recommend_products", {"customer_id": customer_id, "goal": "any"})
        rec = reg.execute("recommend_products", {"customer_id": customer_id, "goal": "any"})
        self.collector.ingest("recommend_products", rec)
        self.emitter.observation("recommend_products",
                                 _summarize_observation("recommend_products", rec), data=rec)

        payload = self.collector.to_payload()
        top = (rec.get("recommendations") or [{}])[0]
        if rec.get("error"):
            payload["answer"] = (f"[Offline mode] Could not recommend products: {rec['error']}.")
        else:
            payload["answer"] = (
                f"[Offline mode] For {rec.get('customer_name')}, the next best product is "
                f"{top.get('product')} ({top.get('band')} propensity, score {top.get('propensity_score')}). "
                f"{top.get('fit_reason','')} Configure a working AI key for full conversational reasoning.")
        self.emitter.final(payload)
        return payload

    def _deterministic_acquisition(self, reg, user_message: str) -> dict[str, Any]:
        product = self._guess_product(user_message)
        self.emitter.plan(
            f"Offline deterministic plan (no LLM): {product} prospect discovery via real tools.",
            steps=["query_customers", "get_transactions", "score_conversion_propensity",
                   "generate_outreach_message", "compliance_check"],
        )

        self.emitter.tool_call("query_customers", {"min_income": 600000, "min_credit_score": 700,
                                                   "excludes_product": product, "limit": 8})
        q = reg.execute("query_customers",
                        {"min_income": 600000, "min_credit_score": 700,
                         "excludes_product": product, "limit": 8})
        self.collector.ingest("query_customers", q)
        self.emitter.observation("query_customers", _summarize_observation("query_customers", q), data=q)

        candidates = q.get("customers", [])[:5]
        scored: list[tuple[float, dict]] = []
        for c in candidates:
            cid = c["id"]
            self.emitter.tool_call("get_transactions", {"customer_id": cid})
            t = reg.execute("get_transactions", {"customer_id": cid})
            self.emitter.observation("get_transactions", _summarize_observation("get_transactions", t), data=t)

            self.emitter.tool_call("score_conversion_propensity",
                                   {"customer_id": cid, "product_category": product})
            sc = reg.execute("score_conversion_propensity",
                             {"customer_id": cid, "product_category": product})
            self.collector.ingest("score_conversion_propensity", sc)
            self.emitter.observation("score_conversion_propensity",
                                     _summarize_observation("score_conversion_propensity", sc), data=sc)
            scored.append((sc.get("score", 0), c))

        scored.sort(key=lambda x: x[0], reverse=True)
        for _, c in scored[:3]:
            cid = c["id"]
            self.emitter.tool_call("generate_outreach_message", {"customer_id": cid, "product": product})
            msg = reg.execute("generate_outreach_message", {"customer_id": cid, "product": product})
            self.collector.ingest("generate_outreach_message", msg)
            self.emitter.observation("generate_outreach_message",
                                     _summarize_observation("generate_outreach_message", msg), data=msg)

            self.emitter.tool_call("compliance_check",
                                   {"message_text": msg.get("message", ""), "product": product})
            chk = reg.execute("compliance_check",
                              {"message_text": msg.get("message", ""), "product": product})
            self.collector.ingest("compliance_check", chk)
            self.emitter.observation("compliance_check",
                                     _summarize_observation("compliance_check", chk), data=chk)

        payload = self.collector.to_payload()
        payload["answer"] = (f"[Offline mode] Found {len(candidates)} {product} prospects, scored them, "
                             f"and drafted compliance-checked messages for the top 3. Configure a working "
                             f"AI key for full conversational agentic reasoning.")
        self.emitter.final(payload)
        return payload

    @staticmethod
    def _extract_customer_id(text: str) -> Optional[int]:
        import re
        m = re.search(r"#?\s*(\d{1,5})", text or "")
        return int(m.group(1)) if m else None

    @staticmethod
    def _looks_like_nbo(text: str) -> bool:
        t = (text or "").lower()
        return any(kw in t for kw in ("recommend", "next best", "best product", "what to offer",
                                      "suggest a product", "nbo"))

    @staticmethod
    def _guess_product(text: str) -> str:
        t = (text or "").lower()
        for kw, prod in [("fixed deposit", "Fixed Deposit"), ("fd", "Fixed Deposit"),
                         ("credit card", "Credit Card"), ("home loan", "Home Loan"),
                         ("mutual fund", "Mutual Fund"), ("insurance", "Insurance"),
                         ("personal loan", "Personal Loan"), ("loan", "Personal Loan")]:
            if kw in t:
                return prod
        return "Personal Loan"


def _compact(result: dict, max_len: int = 2500) -> dict:
    """Trim oversized tool results before feeding back to the LLM (token control)."""
    if not isinstance(result, dict):
        return result
    out = dict(result)
    if "transactions" in out and isinstance(out["transactions"], list):
        out["transactions"] = out["transactions"][:8]
    s = json.dumps(out, default=str)
    if len(s) > max_len and "customers" in out:
        out["customers"] = out["customers"][:8]
    return out
