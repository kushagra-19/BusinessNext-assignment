import { useState } from "react";
import { motion } from "framer-motion";
import type { OutreachMessage } from "../types";
import { ComplianceBadge } from "./ComplianceBadge";
import { ProductBadge } from "./ProductBadge";

function WhatsAppIcon({ className = "h-4 w-4" }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={className} aria-hidden="true">
      <path d="M.057 24l1.687-6.163a11.867 11.867 0 01-1.587-5.946C.16 5.335 5.495 0 12.05 0a11.82 11.82 0 018.413 3.488 11.82 11.82 0 013.48 8.414c-.003 6.557-5.338 11.892-11.893 11.892a11.9 11.9 0 01-5.688-1.448L.057 24zm6.597-3.807c1.676.995 3.276 1.591 5.392 1.592 5.448 0 9.886-4.434 9.889-9.885.002-5.462-4.415-9.89-9.881-9.892-5.452 0-9.887 4.434-9.889 9.884a9.86 9.86 0 001.51 5.26l-.999 3.648 3.978-1.607zm11.387-5.464c-.074-.124-.272-.198-.57-.347-.297-.149-1.758-.868-2.031-.967-.272-.099-.47-.149-.669.149-.198.297-.768.967-.941 1.165-.173.198-.347.223-.644.074-.297-.149-1.255-.462-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.297-.347.446-.521.151-.172.2-.296.3-.495.099-.198.05-.372-.025-.521-.075-.148-.669-1.611-.916-2.206-.242-.579-.487-.501-.669-.51l-.57-.01c-.198 0-.52.074-.792.372s-1.04 1.016-1.04 2.479 1.065 2.876 1.213 3.074c.149.198 2.095 3.2 5.076 4.487.709.306 1.263.489 1.694.626.712.226 1.36.194 1.872.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.29.173-1.414z" />
    </svg>
  );
}

export function MessageCard({ msg }: { msg: OutreachMessage }) {
  const [text, setText] = useState(msg.message);
  const [editing, setEditing] = useState(false);
  const [sent, setSent] = useState(false);
  const [copied, setCopied] = useState(false);

  const fix = msg.compliance && !msg.compliance.pass ? msg.compliance.suggested_fix : null;

  const copy = async () => {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 1200);
  };

  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="glass p-4">
      <div className="mb-2 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-semibold text-ink">{msg.customer_name}</span>
          <ProductBadge product={msg.product} />
        </div>
        <ComplianceBadge compliance={msg.compliance} />
      </div>

      {/* WhatsApp-style outgoing bubble (adapts to theme) */}
      <div className="rounded-2xl rounded-tl-sm bg-[#E7FBD6] p-3 ring-1 ring-emerald-200 dark:bg-emerald-900/30 dark:ring-emerald-800/50">
        {editing ? (
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={5}
            className="w-full resize-none bg-transparent text-sm leading-relaxed text-slate-800 outline-none dark:text-emerald-50"
          />
        ) : (
          <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800 dark:text-emerald-50">
            {text}
          </p>
        )}
      </div>

      {fix && (
        <div className="mt-2 rounded-lg border border-amber-300 bg-amber-50 p-2 text-xs text-amber-800">
          <span className="font-semibold">Suggested fix:</span> {fix}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
        <button
          onClick={() => setEditing((e) => !e)}
          className="chip transition hover:border-accent/50 hover:bg-accent/5 hover:text-accent"
        >
          {editing ? "Done" : "Edit"}
        </button>
        <button
          onClick={copy}
          className="chip transition hover:border-accent/50 hover:bg-accent/5 hover:text-accent"
        >
          {copied ? "Copied!" : "Copy"}
        </button>
        <button
          onClick={() => setSent(true)}
          disabled={sent}
          title={sent ? "Sent (simulated)" : "Send via WhatsApp (simulated)"}
          aria-label={sent ? "Sent" : "Send via WhatsApp"}
          className={`ml-auto inline-flex items-center gap-1.5 rounded-xl px-3 py-1.5 text-xs font-semibold text-white shadow-sm transition active:scale-[0.98] ${
            sent ? "bg-emerald-600/80" : "bg-[#25D366] hover:brightness-105"
          }`}
        >
          <WhatsAppIcon />
          {sent && <span>Sent</span>}
        </button>
      </div>

      {msg.facts_used && (
        <details className="mt-2 text-xs text-muted">
          <summary className="cursor-pointer hover:text-ink">Grounded facts used</summary>
          <pre className="mt-1 overflow-x-auto rounded-lg border border-edge bg-surface2 p-2 font-mono text-[11px] text-ink">
            {JSON.stringify(msg.facts_used, null, 2)}
          </pre>
        </details>
      )}
    </motion.div>
  );
}

export function MessageList({ messages }: { messages: OutreachMessage[] }) {
  if (!messages || messages.length === 0) return null;
  return (
    <div className="space-y-3">
      <h3 className="section-title">Drafted Outreach · {messages.length}</h3>
      {messages.map((m, i) => (
        <MessageCard key={`${m.customer_id}-${i}`} msg={m} />
      ))}
    </div>
  );
}
