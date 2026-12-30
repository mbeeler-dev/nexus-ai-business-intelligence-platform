/** Mirrors backend/app/schemas.py. */

export type Unit = "currency" | "percent" | "number" | "ratio" | "days";
export type Comparison = "year" | "previous";
export type Role = "viewer" | "analyst" | "admin" | "owner";

export interface Me {
  name: string;
  email: string;
  role: Role;
  organization: { name: string; currency: string; is_synthetic: boolean };
}

export interface Period {
  start: string;
  end: string;
}

export interface Figure {
  label: string;
  value: number;
  unit: Unit;
}

export interface Metric {
  key: string;
  label: string;
  unit: Unit;
  value: number | null;
  unavailable_reason: string | null;
  comparison_value: number | null;
  change: number | null;
  change_kind: "relative" | "points" | "absolute";
  higher_is_better: boolean;
  formula: string;
  inputs: Figure[];
  sources: string[];
  notes: string[];
}

export interface Summary {
  period: Period;
  comparison_period: Period | null;
  history: Period;
  metrics: Metric[];
}

export interface SeriesPoint {
  start: string;
  end: string;
  days: number;
  partial: boolean;
  net_revenue: number;
  gross_profit: number;
  ad_spend: number;
  operating_expenses: number;
  operating_profit: number;
  orders: number;
  sessions: number;
}

export interface Series {
  period: Period;
  interval: "day" | "week" | "month";
  points: SeriesPoint[];
}

export interface ChannelRow {
  channel: string;
  orders: number;
  sessions: number;
  conversion_rate: number | null;
  net_revenue: number;
  gross_profit: number;
  ad_spend: number;
  contribution: number;
  roas: number | null;
}

export interface CategoryRow {
  category: string;
  net_revenue: number;
  comparison_revenue: number | null;
  change: number | null;
}

export interface Breakdown {
  period: Period;
  comparison_period: Period | null;
  channels: ChannelRow[];
  categories: CategoryRow[];
}

export interface Forecast {
  points: {
    week_end: string;
    actual: number | null;
    forecast: number | null;
    low: number | null;
    high: number | null;
  }[];
  horizon_weeks: number;
  horizon_total: number;
  models: { name: string; description: string; wape: number; selected: boolean }[];
  backtest_origins: number;
  interval_note: string;
  limitations: string[];
}

export interface Insight {
  id: string;
  severity: "critical" | "warning" | "positive";
  title: string;
  detail: string;
  evidence: Figure[];
  rule: string;
}

export interface Insights {
  period: Period;
  method: "rules";
  insights: Insight[];
}

export interface Answer {
  answered: boolean;
  method: "deterministic";
  text: string;
  period: Period | null;
  figures: Figure[];
  formula: string | null;
  suggestions: string[];
}

export interface Decision {
  id: number;
  title: string;
  rationale: string;
  decided_on: string;
  decided_by: string;
}

export interface DataProfile {
  history: Period | null;
  is_synthetic: boolean;
  tables: { table: string; rows: number }[];
}
export interface AuditEntry {
  id: number;
  action: string;
  detail: Record<string, string | number>;
  created_at: string;
}
