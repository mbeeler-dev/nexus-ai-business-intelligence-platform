"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { axisTick, ChartCard, ChartTooltip } from "@/components/dashboard/chart-card";
import { Card, QueryState } from "@/components/ui/card";
import { formatCompact, formatMonth, formatShortDay, formatSpan, formatValue } from "@/lib/format";
import type { Series, SeriesPoint } from "@/lib/types";

const REVENUE = "var(--chart-1)";
const PROFIT = "var(--chart-2)";

export function PerformanceCard({
  query,
  className,
}: {
  query: UseQueryResult<Series>;
  className?: string;
}) {
  if (!query.data)
    return (
      <Card className={className}>
        <QueryState error={query.error} retry={query.refetch} className="h-80" />
      </Card>
    );
  const { points, interval } = query.data;
  const label = (iso: string) => (interval === "month" ? formatMonth(iso) : formatShortDay(iso));
  const name = (p: SeriesPoint) =>
    p.partial ? `${formatSpan(p)} (${p.days} of a full ${interval})` : formatSpan(p);

  return (
    <ChartCard
      title="Revenue and operating profit"
      description={`By ${interval}`}
      className={className}
      legend={[
        { label: "Net revenue", color: REVENUE },
        { label: "Operating profit", color: PROFIT },
      ]}
      table={{
        columns: ["Period", "Net revenue", "Gross profit", "Ad spend", "Expenses", "Op. profit"],
        rows: points.map((p) => [
          name(p),
          ...[
            p.net_revenue,
            p.gross_profit,
            p.ad_spend,
            p.operating_expenses,
            p.operating_profit,
          ].map((v) => formatValue(v, "currency")),
        ]),
      }}
    >
      <div className="h-[21.5rem] pr-4 pb-3">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={points} margin={{ top: 8, right: 8, left: 4 }}>
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis
              dataKey="start"
              tickFormatter={label}
              tick={axisTick}
              tickLine={false}
              axisLine={false}
              minTickGap={28}
            />
            <YAxis
              tickFormatter={formatCompact}
              tick={axisTick}
              tickLine={false}
              axisLine={false}
              width={62}
            />
            <ReferenceLine y={0} stroke="var(--muted-foreground)" strokeOpacity={0.5} />
            <Tooltip
              cursor={{ stroke: "var(--muted-foreground)", strokeOpacity: 0.4 }}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as SeriesPoint | undefined;
                if (!active || !point) return null;
                return (
                  <ChartTooltip
                    title={name(point)}
                    rows={[
                      {
                        label: "Net revenue",
                        value: formatValue(point.net_revenue, "currency"),
                        color: REVENUE,
                      },
                      {
                        label: "Operating profit",
                        value: formatValue(point.operating_profit, "currency"),
                        color: PROFIT,
                      },
                    ]}
                  />
                );
              }}
            />
            <Area
              dataKey="net_revenue"
              type="monotone"
              stroke={REVENUE}
              strokeWidth={2}
              fill={REVENUE}
              fillOpacity={0.1}
              activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }}
              animationDuration={500}
            />
            <Line
              dataKey="operating_profit"
              type="monotone"
              stroke={PROFIT}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }}
              animationDuration={500}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}
