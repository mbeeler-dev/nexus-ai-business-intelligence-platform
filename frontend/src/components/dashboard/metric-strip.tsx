"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { useState } from "react";

import { Card, QueryState } from "@/components/ui/card";
import { Sheet } from "@/components/ui/sheet";
import { formatChange, formatSpan, formatTile, formatValue } from "@/lib/format";
import type { Metric, Summary } from "@/lib/types";
import { cn } from "@/lib/utils";

function Change({ metric }: { metric: Metric }) {
  if (metric.value === null)
    return <span className="text-xs text-muted-foreground">Needs more history</span>;
  if (metric.change === null)
    return <span className="text-xs text-muted-foreground">No comparison yet</span>;
  // A change too small to show at this precision is no change.
  const flat = !/[1-9]/.test(formatChange(metric));
  const Icon = flat ? Minus : metric.change > 0 ? ArrowUpRight : ArrowDownRight;
  const good = metric.change > 0 === metric.higher_is_better;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 text-[13px] font-medium",
        !flat && (good ? "text-success" : "text-destructive"),
      )}
    >
      <Icon className="size-3.5" aria-hidden />
      {formatChange(metric)}
      <span className="sr-only">
        {flat ? "same as" : good ? "better than" : "worse than"} the comparison period
      </span>
    </span>
  );
}

function Inspector({ metric, summary }: { metric: Metric; summary: Summary }) {
  return (
    <div className="space-y-6 px-5 pt-4 pb-8 text-sm">
      <div>
        <p className="text-3xl font-semibold">
          {metric.value === null ? "Not available" : formatValue(metric.value, metric.unit)}
        </p>
        {metric.unavailable_reason && (
          <p className="mt-1 text-muted-foreground">{metric.unavailable_reason}</p>
        )}
        {metric.comparison_value !== null && summary.comparison_period && (
          <p className="mt-1 text-muted-foreground">
            {formatValue(metric.comparison_value, metric.unit)} in{" "}
            {formatSpan(summary.comparison_period)}
          </p>
        )}
      </div>
      <section>
        <h3 className="font-semibold">Formula</h3>
        <p className="mt-1.5 rounded-lg bg-muted px-3 py-2.5">{metric.formula}</p>
      </section>
      <section>
        <h3 className="font-semibold">Inputs from stored data</h3>
        <dl className="mt-1.5 divide-y">
          {metric.inputs.map((input) => (
            <div key={input.label} className="flex justify-between gap-4 py-2">
              <dt className="text-muted-foreground">{input.label}</dt>
              <dd className="font-medium tabular-nums">{formatValue(input.value, input.unit)}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section>
        <h3 className="font-semibold">How it is counted</h3>
        <ul className="mt-1.5 list-disc space-y-1.5 pl-4 text-muted-foreground">
          {metric.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      </section>
      <section>
        <h3 className="font-semibold">Source tables</h3>
        <p className="mt-1.5 font-mono text-[13px] text-muted-foreground">
          {metric.sources.join(", ")}
        </p>
      </section>
    </div>
  );
}

export function MetricStrip({ query }: { query: UseQueryResult<Summary> }) {
  const [openKey, setOpenKey] = useState<string | null>(null);
  const { data: summary } = query;
  if (!summary)
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-16" />
      </Card>
    );
  const open = summary.metrics.find((m) => m.key === openKey);
  return (
    <>
      {/* The 1px gap over the border colour draws the dividers at every column count. */}
      <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border bg-border md:grid-cols-3 xl:grid-cols-6">
        {summary.metrics.map((metric) => (
          <button
            key={metric.key}
            onClick={() => setOpenKey(metric.key)}
            aria-haspopup="dialog"
            className="group bg-card px-4 py-3.5 text-left transition-colors -outline-offset-2 hover:bg-muted"
          >
            <span className="text-[13px] text-muted-foreground">{metric.label}</span>
            <span
              className="mt-1 block text-2xl font-semibold"
              data-testid={`metric-${metric.key}`}
            >
              {metric.value === null ? "—" : formatTile(metric.value, metric.unit)}
            </span>
            <span className="mt-1 flex items-center justify-between gap-2">
              <Change metric={metric} />
              <span className="text-xs text-primary-text opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
                Inspect
              </span>
            </span>
          </button>
        ))}
      </div>
      <Sheet
        open={Boolean(open)}
        onOpenChange={(isOpen) => !isOpen && setOpenKey(null)}
        title={open?.label}
        description={formatSpan(summary.period)}
      >
        {open && <Inspector metric={open} summary={summary} />}
      </Sheet>
    </>
  );
}
