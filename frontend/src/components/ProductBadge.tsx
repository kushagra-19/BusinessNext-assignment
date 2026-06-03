export function ProductBadge({ product }: { product?: string }) {
  if (!product) return null;
  return <span className="chip border-accent/30 bg-accent/10 text-accent">{product}</span>;
}

export function BandBadge({ band }: { band?: string }) {
  const map: Record<string, string> = {
    High: "border-emerald-300 bg-emerald-50 text-emerald-700",
    Medium: "border-amber-300 bg-amber-50 text-amber-700",
    Low: "border-edge bg-surface2 text-muted",
  };
  if (!band) return null;
  return <span className={`chip ${map[band] || ""}`}>{band}</span>;
}
