import type { ComplianceResult } from "../types";

export function ComplianceBadge({ compliance }: { compliance?: ComplianceResult }) {
  if (!compliance) {
    return <span className="chip">compliance: pending</span>;
  }
  if (compliance.pass) {
    return (
      <span className="chip border-emerald-300 bg-emerald-50 text-emerald-700">✓ Compliant</span>
    );
  }
  return (
    <span
      className="chip border-rose-300 bg-rose-50 text-rose-700"
      title={compliance.violations.map((v) => `${v.rule}: ${v.fix}`).join("\n")}
    >
      ✕ {compliance.violations.length} violation
      {compliance.violations.length === 1 ? "" : "s"}
    </span>
  );
}
