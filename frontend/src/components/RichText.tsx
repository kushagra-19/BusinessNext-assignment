import { Fragment, type ReactNode } from "react";

// Minimal, safe inline-markdown renderer for LLM summaries:
// supports **bold**, *italic*, `code`, bullet lines (- / * / •) and line breaks.
function renderInline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g).filter(Boolean);
  return parts.map((p, i) => {
    if (/^\*\*[^*]+\*\*$/.test(p)) return <strong key={i}>{p.slice(2, -2)}</strong>;
    if (/^\*[^*]+\*$/.test(p)) return <em key={i}>{p.slice(1, -1)}</em>;
    if (/^`[^`]+`$/.test(p))
      return (
        <code key={i} className="rounded bg-surface2 px-1 py-0.5 font-mono text-[0.85em]">
          {p.slice(1, -1)}
        </code>
      );
    return <Fragment key={i}>{p}</Fragment>;
  });
}

export function RichText({ text, className = "" }: { text: string; className?: string }) {
  const lines = text.split(/\n/);
  return (
    <div className={`space-y-1 ${className}`}>
      {lines.map((line, i) => {
        const isBullet = /^\s*[-*•]\s+/.test(line);
        const content = isBullet ? line.replace(/^\s*[-*•]\s+/, "") : line;
        if (!content.trim()) return null;
        return isBullet ? (
          <div key={i} className="flex gap-2">
            <span className="mt-[2px] text-accent">•</span>
            <span>{renderInline(content)}</span>
          </div>
        ) : (
          <p key={i}>{renderInline(content)}</p>
        );
      })}
    </div>
  );
}
