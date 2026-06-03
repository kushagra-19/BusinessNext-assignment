import { useState } from "react";
import { RichText } from "./RichText";

const EXAMPLES = [
  "Find high-value customers likely to convert for a personal loan this month and draft WhatsApp messages.",
  "Show idle high-balance customers who might want a fixed deposit.",
  "Recommend the next best product for customer #1042 and explain why.",
  "Which customers look likely to churn, and what should I do?",
  "Draft shorter, more formal messages for just the top 3.",
];

export function ChatPanel({
  onSend,
  running,
  answer,
}: {
  onSend: (msg: string) => void;
  running: boolean;
  answer: string;
}) {
  const [text, setText] = useState("");

  const submit = () => {
    const t = text.trim();
    if (!t || running) return;
    onSend(t);
    setText("");
  };

  return (
    <div className="flex h-full flex-col gap-4">
      <div>
        <h2 className="font-serif text-lg font-semibold text-ink">Ask the Copilot</h2>
        <p className="mt-1 text-xs text-muted">Plain English — the agent decides which tools to use.</p>
      </div>

      <div className="flex flex-wrap gap-2">
        {EXAMPLES.map((ex) => (
          <button
            key={ex}
            disabled={running}
            onClick={() => setText(ex)}
            className="chip text-left transition hover:border-accent/50 hover:bg-accent/5 hover:text-accent disabled:opacity-50"
          >
            {ex.length > 46 ? ex.slice(0, 44) + "…" : ex}
          </button>
        ))}
      </div>

      <div className="glass mt-auto p-3">
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
          }}
          rows={4}
          placeholder="e.g. Find HNI customers likely to take a personal loan and message them…"
          className="w-full resize-none bg-transparent text-sm leading-relaxed text-ink outline-none placeholder:text-muted"
        />
        <div className="mt-2 flex items-center justify-between">
          <span className="text-[11px] text-muted">⌘ / Ctrl + Enter to send</span>
          <button onClick={submit} disabled={running || !text.trim()} className="btn-accent">
            {running ? "Running…" : "Send"}
          </button>
        </div>
      </div>

      {answer && (
        <div className="glass border-l-4 border-l-accent p-4 text-sm leading-relaxed text-ink">
          <div className="mb-1.5 section-title text-accent">Copilot Summary</div>
          <RichText text={answer} />
        </div>
      )}
    </div>
  );
}
