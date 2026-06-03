// Shared types mirroring the backend Pydantic / tool I/O schemas.

export type TraceEventType =
  | "open"
  | "plan"
  | "tool_call"
  | "observation"
  | "decision"
  | "provider_retry"
  | "provider_fallback"
  | "provider_used"
  | "provider_skip"
  | "final"
  | "error"
  | "done";

export interface TraceEvent {
  type: TraceEventType;
  step?: number;
  payload: any;
}

export interface Factor {
  name: string;
  contribution: number;
  direction: "positive" | "negative";
  explanation: string;
}

export interface ScoredCustomer {
  id: number;
  name?: string;
  segment?: string;
  annual_income?: number;
  balance?: number;
  tenure_months?: number;
  credit_score?: number;
  city?: string;
  score?: number;
  band?: "High" | "Medium" | "Low";
  product?: string;
  factors?: Factor[];
}

export interface Violation {
  rule: string;
  severity: "high" | "medium" | "low";
  snippet: string;
  fix: string;
}

export interface ComplianceResult {
  pass: boolean;
  violations: Violation[];
  suggested_fix?: string;
}

export interface OutreachMessage {
  customer_id: number;
  customer_name?: string;
  phone?: string;
  product?: string;
  tone?: string;
  language?: string;
  message: string;
  facts_used?: Record<string, any>;
  generated_by?: string;
  compliance?: ComplianceResult;
}

export interface Recommendation {
  customer_id: number;
  customer_name?: string;
  goal?: string;
  recommendations: {
    product: string;
    category: string;
    interest_rate: number;
    eligible: boolean;
    eligibility_reasons: string[];
    already_held: boolean;
    propensity_score: number;
    band: string;
    fit_reason: string;
    top_factors: Factor[];
  }[];
}

export interface FinalPayload {
  answer?: string;
  clarification?: string;
  needs_clarification?: boolean;
  customers: ScoredCustomer[];
  scores: any[];
  recommendations: Recommendation[];
  messages: OutreachMessage[];
  compliance: ComplianceResult[];
}

// Trace items as reduced for the UI timeline.
export interface TraceItem {
  id: string;
  kind: TraceEventType;
  title: string;
  detail?: string;
  data?: any;
  step?: number;
}
