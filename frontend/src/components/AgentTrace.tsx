import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import type { TraceItem, TraceEventType } from "../types";

const ICON: Record<string, string> = {
  plan: "🧭",
  tool_call: "🔧",
  observation: "📊",
  decision: "🤖",
  provider_retry: "🔁",
  provider_fallback: "↪️",
  provider_used: "🟢",
  provider_skip: "⚪",
  error: "⚠️",
};

const ACCENT: Partial<Record<TraceEventType, string>> = {
  plan: "text-indigo-700",
  tool_call: "text-violet-700",
  observation: "text-emerald-700",
  decision: "text-fuchsia-700",
  error: "text-rose-600",
};

function TraceRow({ item }: { item: TraceItem }) {
  const [open, setOpen] = useState(false);
  const hasData = item.data !== undefined && item.data !== null;
  return (
    <motion.li
      initial={{ opacity: 0, x: -10 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.25 }}
      className="relative pl-8"
    >
      <span className="absolute left-1 top-1 grid h-5 w-5 place-items-center rounded-full bg-surface text-[11px] shadow-sm ring-1 ring-edge">
        {ICON[item.kind] || "•"}
      </span>
      <div className="pb-4">
        <div className={`text-sm font-medium ${ACCENT[item.kind] || "text-ink"}`}>
          {item.kind === "tool_call" ? <span className="font-mono">{item.title}</span> : item.title}
        </div>
        {item.detail && (
          <div className="mt-0.5 break-words font-mono text-xs text-muted">{item.detail}</div>
        )}
        {hasData && (
          <button
            onClick={() => setOpen((o) => !o)}
            className="mt-1 text-[11px] font-medium text-accent hover:underline"
          >
            {open ? "hide result" : "view result"}
          </button>
        )}
        {open && hasData && (
          <pre className="mt-1 max-h-56 overflow-auto rounded-lg border border-edge bg-surface2 p-2 font-mono text-[11px] text-ink">
            {JSON.stringify(item.data, null, 2)}
          </pre>
        )}
      </div>
    </motion.li>
  );
}

export function AgentTrace({ trace, running }: { trace: TraceItem[]; running: boolean }) {
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [trace.length]);

  return (
    <div className="flex h-full flex-col">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="font-serif text-lg font-semibold text-ink">Agent Reasoning</h2>
        {running && (
          <span className="flex items-center gap-1.5 rounded-full bg-accent/10 px-2.5 py-1 text-xs font-medium text-accent">
            <span className="h-1.5 w-1.5 animate-pulseDot rounded-full bg-accent" />
            working
          </span>
        )}
      </div>

      {/* Indeterminate progress bar while the agent is working */}
      <div className="mb-3 h-[3px]">
        {running && (
          <div className="progress-track">
            <span />
          </div>
        )}
      </div>

      <div className="relative flex-1 overflow-y-auto">
        {trace.length === 0 && !running && (
          <div className="grid h-full place-items-center text-center text-sm text-muted">
            <div>
              <div className="mb-3 text-3xl opacity-70">⚖︎</div>
              The agent's plan, tool calls, decisions and observations
              <br />
              stream here in real time.
            </div>
          </div>
        )}

        {trace.length === 0 && running && (
          <div className="grid h-full place-items-center text-center">
            <div className="flex flex-col items-center gap-3 text-sm text-muted">
              <span className="flex gap-1.5">
                <span className="h-2.5 w-2.5 animate-pulseDot rounded-full bg-accent" />
                <span
                  className="h-2.5 w-2.5 animate-pulseDot rounded-full bg-accent2"
                  style={{ animationDelay: "0.2s" }}
                />
                <span
                  className="h-2.5 w-2.5 animate-pulseDot rounded-full bg-accent"
                  style={{ animationDelay: "0.4s" }}
                />
              </span>
              <span>Analyzing your request and choosing the first step…</span>
            </div>
          </div>
        )}

        <ol className="relative ml-2 border-l border-edge">
          <AnimatePresence initial={false}>
            {trace.map((item) => (
              <TraceRow key={item.id} item={item} />
            ))}
          </AnimatePresence>
        </ol>
        <div ref={endRef} />
      </div>
    </div>
  );
}
