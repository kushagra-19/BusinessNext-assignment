import { useState } from "react";
import { motion } from "framer-motion";
import type { ScoredCustomer } from "../types";
import { BandBadge } from "./ProductBadge";

function inr(n?: number) {
  if (n === undefined || n === null) return "—";
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(2)}Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(1)}L`;
  return `₹${n.toLocaleString("en-IN")}`;
}

function ScoreRing({ score }: { score?: number }) {
  const s = score ?? 0;
  const hue = s >= 66 ? "#059669" : s >= 40 ? "#D97706" : "#94A3B8";
  return (
    <div
      className="relative grid h-12 w-12 place-items-center rounded-full"
      style={{ background: `conic-gradient(${hue} ${s * 3.6}deg, rgb(var(--c-edge)) 0deg)` }}
    >
      <div className="grid h-9 w-9 place-items-center rounded-full bg-surface text-xs font-bold text-ink shadow-sm">
        {score !== undefined ? Math.round(s) : "—"}
      </div>
    </div>
  );
}

function CustomerCard({ c }: { c: ScoredCustomer }) {
  const [open, setOpen] = useState(false);
  return (
    <motion.div
      layout
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className="glass p-4"
    >
      <div className="flex items-center gap-3">
        <ScoreRing score={c.score} />
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate font-semibold text-ink">{c.name || `Customer #${c.id}`}</span>
            <span className="text-xs text-muted">#{c.id}</span>
            <BandBadge band={c.band} />
          </div>
          <div className="mt-0.5 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted">
            {c.segment && <span>{c.segment}</span>}
            <span>Income {inr(c.annual_income)}</span>
            <span>Bal {inr(c.balance)}</span>
            {c.credit_score && <span>CIBIL {c.credit_score}</span>}
            {c.city && <span>{c.city}</span>}
          </div>
        </div>
      </div>

      {c.factors && c.factors.length > 0 && (
        <>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {c.factors.slice(0, 4).map((f, i) => (
              <span
                key={i}
                className={`chip ${
                  f.direction === "positive"
                    ? "border-emerald-300 bg-emerald-50 text-emerald-700"
                    : "border-rose-300 bg-rose-50 text-rose-700"
                }`}
              >
                {f.direction === "positive" ? "▲" : "▼"} {f.name}
              </span>
            ))}
          </div>
          <button
            onClick={() => setOpen((o) => !o)}
            className="mt-2 text-xs font-medium text-accent hover:underline"
          >
            {open ? "Hide reasoning" : "Why?"}
          </button>
          {open && (
            <ul className="mt-2 space-y-1 text-xs text-muted">
              {c.factors.map((f, i) => (
                <li key={i} className="flex gap-2">
                  <span
                    className={
                      "font-semibold " +
                      (f.direction === "positive" ? "text-emerald-600" : "text-rose-600")
                    }
                  >
                    {f.contribution > 0 ? "+" : ""}
                    {f.contribution}
                  </span>
                  <span>{f.explanation}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </motion.div>
  );
}

export function CustomerTable({ customers }: { customers: ScoredCustomer[] }) {
  if (!customers || customers.length === 0) return null;
  return (
    <div className="space-y-3">
      <h3 className="section-title">Ranked Customers · {customers.length}</h3>
      {customers.map((c) => (
        <CustomerCard key={c.id} c={c} />
      ))}
    </div>
  );
}
