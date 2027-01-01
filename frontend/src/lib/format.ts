import type { Metric, Portion, Unit } from "./types";

const usd = (options: Intl.NumberFormatOptions) =>
  new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", ...options });
const compactUsd = usd({ notation: "compact", maximumFractionDigits: 1 });
const wholeUsd = usd({ maximumFractionDigits: 0 });
const centsUsd = usd({});
const number = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });

/** Intl writes a hyphen for negatives; a true minus lines up with the plus sign. */
const minus = (text: string) => text.replace("-", "−");

export function formatCompact(value: number) {
  return minus((Math.abs(value) >= 10_000 ? compactUsd : wholeUsd).format(value));
}

export function formatValue(value: number, unit: Unit): string {
  switch (unit) {
    case "currency":
      return minus((Math.abs(value) >= 1000 ? wholeUsd : centsUsd).format(value));
    case "percent":
      return `${(value * 100).toFixed(1)}%`;
    case "ratio":
      return `${value.toFixed(2)}×`;
    case "days":
      return `${number.format(value)} days`;
    case "number":
      return number.format(value);
  }
}

export function formatTile(value: number, unit: Unit) {
  return unit === "currency" && Math.abs(value) >= 10_000
    ? formatCompact(value)
    : formatValue(value, unit);
}

export function formatChange(metric: Metric) {
  const change = metric.change ?? 0;
  const size = Math.abs(change);
  const sign = change < 0 ? "−" : "+";
  if (metric.change_kind === "relative") return `${sign}${(size * 100).toFixed(1)}%`;
  if (metric.change_kind === "points") return `${sign}${(size * 100).toFixed(1)} pts`;
  return `${sign}${formatCompact(size)}`;
}

// API dates are plain calendar days. Formatting in UTC stops them shifting by timezone.
const day = (options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat("en-US", { timeZone: "UTC", ...options });
const shortDay = day({ month: "short", day: "numeric" });
const fullDay = day({ month: "short", day: "numeric", year: "numeric" });
const monthYear = day({ month: "short", year: "2-digit" });

export const formatShortDay = (iso: string) => shortDay.format(new Date(iso));
export const formatDay = (iso: string) => fullDay.format(new Date(iso));
export const formatMonth = (iso: string) => monthYear.format(new Date(iso));
export const formatSpan = (p: { start: string; end: string }) =>
  p.start === p.end ? formatDay(p.start) : `${formatDay(p.start)} – ${formatDay(p.end)}`;

export function addDays(iso: string, days: number) {
  const date = new Date(iso);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

// Timestamps are moments, so these two use the reader's own timezone.
const moment = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});
export const formatMoment = (iso: string) => moment.format(new Date(iso));
export const formatCost = (usd: number | null) =>
  usd === null ? "Unknown" : usd === 0 ? "$0" : `$${usd.toFixed(4)}`;
export const formatMs = (ms: number | null) =>
  ms === null ? "–" : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
/** A percentage only where there is something to take it of. */
export const formatPortion = ({ count, of }: Portion) =>
  of ? formatValue(count / of, "percent") : "No data";
