import { useCallback, useEffect, useRef, useState } from "react";
import { streamChat } from "../services/api";
import type { FinalPayload, TraceEvent, TraceItem } from "../types";

let _seq = 0;
const nextId = () => `t${_seq++}`;

// Minimum spacing between revealed steps. Live events (which arrive seconds
// apart from the LLM) show almost immediately; a burst of events (offline
// mode) is staggered by this gap so the reasoning still reads turn-by-turn.
const MIN_GAP_MS = 400;

// ── plain-English phrasing ────────────────────────────────────────────
const TOOL_PHRASE: Record<string, string> = {
  query_customers: "Searching for matching customers",
  get_transactions: "Reviewing the customer's recent transactions",
  score_conversion_propensity: "Scoring how likely the customer is to convert",
  recommend_products: "Finding the best products to offer",
  generate_outreach_message: "Writing a personalized WhatsApp message",
  compliance_check: "Checking the message against compliance rules",
};

function money(n: number): string {
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(1)} Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)} L`;
  return `₹${Number(n).toLocaleString("en-IN")}`;
}

function describeFilters(a: Record<string, any>): string {
  const parts: string[] = [];
  if (a.segment) parts.push(`${a.segment} customers`);
  if (a.min_income) parts.push(`income over ${money(a.min_income)}`);
  if (a.max_income) parts.push(`income under ${money(a.max_income)}`);
  if (a.min_balance) parts.push(`balance over ${money(a.min_balance)}`);
  if (a.min_credit_score) parts.push(`a strong credit score`);
  if (a.city) parts.push(`in ${a.city}`);
  if (a.excludes_product) parts.push(`who don't already have a ${a.excludes_product}`);
  if (a.holds_product) parts.push(`who hold a ${a.holds_product}`);
  return parts.length ? parts.join(", ") : "across the customer base";
}

function describeToolCall(tool: string, args: Record<string, any>): { title: string; detail?: string } {
  const retry = !!args._retry;
  const base = TOOL_PHRASE[tool] || tool;
  const title = retry ? `Trying again — ${base.toLowerCase()}` : base;

  if (tool === "query_customers") return { title, detail: describeFilters(args) };
  if (tool === "recommend_products")
    return { title, detail: `for customer #${args.customer_id}` };
  if (args.customer_id !== undefined) {
    const extra: string[] = [`customer #${args.customer_id}`];
    if (args.product) extra.push(`about a ${args.product}`);
    if (args.product_category) extra.push(`for a ${args.product_category}`);
    if (args.tone) extra.push(`${args.tone} tone`);
    return { title, detail: extra.join(", ") };
  }
  return { title };
}

// Returns null for events we don't want to clutter the timeline with.
function titleFor(ev: TraceEvent): { title: string; detail?: string } | null {
  const p = ev.payload || {};
  switch (ev.type) {
    case "plan":
      return { title: p.text || "Planning the approach", detail: (p.steps || []).join("  ·  ") };
    case "tool_call":
      return describeToolCall(p.tool, p.args || {});
    case "observation":
      return { title: "Here's what came back", detail: p.summary };
    case "decision":
      return {
        title: "Making a judgement call",
        detail:
          p.decision?.chosen !== undefined
            ? `${p.decision.chosen}${p.decision.reason ? ` — ${p.decision.reason}` : ""}`
            : p.question,
      };
    case "provider_retry":
      return { title: "The AI service is busy — trying again in a moment" };
    case "provider_fallback":
      return { title: "Switching to a backup AI provider" };
    case "provider_used":
      return { title: "Connected to the AI" };
    // Hidden: internal noise that doesn't help a human follow along.
    case "provider_skip":
      return null;
    case "error":
      return { title: "Heads up", detail: p.message };
    default:
      return null;
  }
}

export interface AgentStreamState {
  trace: TraceItem[];
  result: FinalPayload | null;
  running: boolean;
  conversationId: string | null;
  answer: string;
  send: (message: string) => Promise<void>;
  clear: () => void;
}

export function useAgentStream(): AgentStreamState {
  const [trace, setTrace] = useState<TraceItem[]>([]);
  const [result, setResult] = useState<FinalPayload | null>(null);
  const [running, setRunning] = useState(false);
  const [answer, setAnswer] = useState("");
  const convId = useRef<string | null>(null);
  const abort = useRef<AbortController | null>(null);

  // Progressive-reveal machinery: events stream into a queue and are released
  // with a minimum gap, so live events appear promptly while bursts stagger.
  const pending = useRef<TraceEvent[]>([]);
  const streamDone = useRef(false);
  const lastReveal = useRef(0);
  const revealTimer = useRef<number | null>(null);

  const clearReveal = () => {
    if (revealTimer.current !== null) {
      window.clearTimeout(revealTimer.current);
      revealTimer.current = null;
    }
  };

  const applyEvent = useCallback((ev: TraceEvent) => {
    if (ev.type === "final") {
      setResult(ev.payload as FinalPayload);
      setAnswer(ev.payload.answer || "");
      return;
    }
    const info = titleFor(ev);
    if (!info) return; // skipped (noise)
    setTrace((prev) => [
      ...prev,
      { id: nextId(), kind: ev.type, title: info.title, detail: info.detail, data: ev.payload?.data, step: ev.step },
    ]);
  }, []);

  // Reveal one queued event, respecting MIN_GAP_MS, then reschedule.
  const drain = useCallback(() => {
    if (revealTimer.current !== null) return; // a reveal is already pending
    if (pending.current.length === 0) {
      if (streamDone.current) setRunning(false);
      return;
    }
    const wait = Math.max(0, MIN_GAP_MS - (Date.now() - lastReveal.current));
    revealTimer.current = window.setTimeout(() => {
      revealTimer.current = null;
      const ev = pending.current.shift();
      if (ev) {
        applyEvent(ev);
        lastReveal.current = Date.now();
      }
      drain();
    }, wait);
  }, [applyEvent]);

  const handle = useCallback(
    (ev: TraceEvent) => {
      if (ev.type === "open") {
        convId.current = ev.payload.conversation_id;
        return;
      }
      if (ev.type === "done") {
        streamDone.current = true;
        drain();
        return;
      }
      pending.current.push(ev);
      drain();
    },
    [drain]
  );

  const send = useCallback(
    async (message: string) => {
      clearReveal();
      pending.current = [];
      streamDone.current = false;
      lastReveal.current = 0;
      setRunning(true);
      setResult(null);
      setAnswer("");
      setTrace([]);
      abort.current = new AbortController();
      try {
        await streamChat(message, convId.current, handle, abort.current.signal);
      } catch (e: any) {
        pending.current.push({ type: "error", payload: { message: String(e) } } as TraceEvent);
      } finally {
        // Let the reveal loop drain whatever is left, then stop.
        streamDone.current = true;
        drain();
      }
    },
    [handle, drain]
  );

  const clear = useCallback(() => {
    clearReveal();
    pending.current = [];
    setTrace([]);
    setResult(null);
    setAnswer("");
  }, []);

  useEffect(() => () => clearReveal(), []);

  return { trace, result, running, conversationId: convId.current, answer, send, clear };
}
