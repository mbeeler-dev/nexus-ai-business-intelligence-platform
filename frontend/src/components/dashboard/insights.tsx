"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { ChevronDown, CircleAlert, TrendingUp, TriangleAlert } from "lucide-react";

import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { formatDay, formatValue } from "@/lib/format";
import type { Insights as InsightsData } from "@/lib/types";
import { cn } from "@/lib/utils";

const SEVERITY = {
  critical: { icon: CircleAlert, tone: "text-destructive", label: "Critical" },
  warning: { icon: TriangleAlert, tone: "text-warning", label: "Warning" },
  positive: { icon: TrendingUp, tone: "text-success", label: "Good news" },
};

export function Insights({ query }: { query: UseQueryResult<InsightsData> }) {
  if (!query.data)
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-80" />
      </Card>
    );
  const { insights, period } = query.data;
  return (
    <Card className="flex min-w-0 flex-col">
      <CardHeader
        title="Alerts"
        description={`Found by fixed rules, not AI, in the 90 days to ${formatDay(period.end)}`}
      />
      {insights.length === 0 && (
        <p className="px-5 pb-5 text-sm text-muted-foreground">No rule was triggered.</p>
      )}
      <ul className="max-h-[21.5rem] flex-1 divide-y overflow-y-auto border-t">
        {insights.map((insight) => {
          const { icon: Icon, tone, label } = SEVERITY[insight.severity];
          return (
            <li key={insight.id}>
              <details className="group px-5 py-3 text-sm">
                <summary className="flex list-none gap-2.5 [&::-webkit-details-marker]:hidden">
                  <Icon className={cn("mt-0.5 size-4 shrink-0", tone)} aria-label={label} />
                  <span className="flex-1 font-medium">{insight.title}</span>
                  <ChevronDown className="mt-0.5 size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" />
                </summary>
                <div className="mt-2 pl-6.5 text-[13px]">
                  <p className="text-muted-foreground">{insight.detail}</p>
                  <dl className="mt-2">
                    {insight.evidence.map((e) => (
                      <div key={e.label} className="flex justify-between gap-4 py-0.5">
                        <dt className="text-muted-foreground">{e.label}</dt>
                        <dd className="font-medium whitespace-nowrap tabular-nums">
                          {formatValue(e.value, e.unit)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                  <p className="mt-2 text-muted-foreground">Rule: {insight.rule}</p>
                </div>
              </details>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
