import { useState } from "react";
import { motion } from "framer-motion";
import type { Recommendation } from "../types";
import { BandBadge } from "./ProductBadge";

function ProductRow({ rec }: { rec: Recommendation["recommendations"][number] }) {
  const [open, setOpen] = useState(false);
  return (
    <div
      className={`rounded-xl border p-3 transition ${
        rec.eligible ? "border-edge bg-surface" : "border-edge bg-surface2/60 opacity-80"
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-ink">{rec.product}</span>
            {rec.already_held && (
              <span className="chip">held</span>
            )}
          </div>
          <div className="mt-0.5 text-xs text-muted">
            {rec.category}
            {rec.interest_rate > 0 && ` · ${rec.interest_rate}% p.a.`}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <BandBadge band={rec.band} />
          <span className="grid h-9 w-9 place-items-center rounded-full bg-accent/10 text-xs font-bold text-accent">
            {Math.round(rec.propensity_score)}
          </span>
        </div>
      </div>

      <div className="mt-2 flex items-center gap-2 text-xs">
        {rec.eligible ? (
          <span className="font-medium text-emerald-700">✓ Eligible</span>
        ) : (
          <span className="font-medium text-rose-600">✕ Not eligible</span>
        )}
        <span className="truncate text-muted">— {rec.fit_reason}</span>
      </div>

      {!rec.eligible && rec.eligibility_reasons.length > 0 && (
        <div className="mt-1 text-[11px] text-rose-600/90">
          {rec.eligibility_reasons.join("; ")}
        </div>
      )}

      {rec.top_factors && rec.top_factors.length > 0 && (
        <>
          <button
            onClick={() => setOpen((o) => !o)}
            className="mt-2 text-[11px] font-medium text-accent hover:underline"
          >
            {open ? "Hide factors" : "Why this fit?"}
          </button>
          {open && (
            <ul className="mt-1 space-y-1 text-[11px] text-muted">
              {rec.top_factors.map((f, i) => (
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
    </div>
  );
}

function RecommendationSet({ set }: { set: Recommendation }) {
  // Show the strongest few; keep the card compact.
  const items = (set.recommendations || []).slice(0, 5);
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="glass p-4">
      <div className="mb-3 flex items-center justify-between">
        <span className="font-semibold text-ink">
          {set.customer_name || `Customer #${set.customer_id}`}
        </span>
        {set.goal && set.goal !== "any" && (
          <span className="chip border-accent/30 bg-accent/10 text-accent">goal: {set.goal}</span>
        )}
      </div>
      <div className="space-y-2">
        {items.map((r, i) => (
          <ProductRow key={i} rec={r} />
        ))}
      </div>
    </motion.div>
  );
}

export function RecommendationList({ recommendations }: { recommendations: Recommendation[] }) {
  if (!recommendations || recommendations.length === 0) return null;
  return (
    <div className="space-y-3">
      <h3 className="section-title">Next-Best-Offer · {recommendations.length}</h3>
      {recommendations.map((set, i) => (
        <RecommendationSet key={`${set.customer_id}-${i}`} set={set} />
      ))}
    </div>
  );
}
