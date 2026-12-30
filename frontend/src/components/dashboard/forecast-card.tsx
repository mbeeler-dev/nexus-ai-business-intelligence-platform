"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { axisTick, ChartCard, ChartTooltip } from "@/components/dashboard/chart-card";
import { Card, QueryState } from "@/components/ui/card";
import { formatCompact, formatDay, formatShortDay, formatValue } from "@/lib/format";
import type { Forecast } from "@/lib/types";

const COLOR = "var(--chart-1)";
type Point = Forecast["points"][number] & { band: [number, number] | null };

export function ForecastCard({
  query,
  className,
}: {
  query: UseQueryResult<Forecast>;
  className?: string;
}) {
  if (!query.data)
    return (
      <Card className={className}>
        <QueryState error={query.error} retry={query.refetch} className="h-72" />
      </Card>
    );
  const { points, horizon_total, horizon_weeks, models, backtest_origins } = query.data;
  const money = (value: number | null) => (value === null ? "—" : formatValue(value, "currency"));
  const data: Point[] = points.map((p, i) => {
    // Start the dashed line and its range at the last actual week so the two lines join.
    const joins = p.actual !== null && points[i + 1]?.forecast != null;
    return {
      ...p,
      forecast: joins ? p.actual : p.forecast,
      band:
        joins && p.actual !== null
          ? [p.actual, p.actual]
          : p.low !== null && p.high !== null
            ? [p.low, p.high]
            : null,
    };
  });
  return (
    <ChartCard
      title="Revenue forecast"
      description={`About ${formatCompact(horizon_total)} expected over the next ${horizon_weeks} weeks. Always starts from the latest data.`}
      className={className}
      legend={[
        { label: "Actual, by week", color: COLOR },
        { label: "Forecast, with 80% range", color: COLOR, dashed: true },
      ]}
      table={{
        columns: ["Week ending", "Actual", "Forecast", "Low", "High"],
        rows: points.map((p) => [
          formatDay(p.week_end),
          money(p.actual),
          money(p.forecast),
          money(p.low),
          money(p.high),
        ]),
      }}
      footer={
        <details className="border-t px-5 py-3 text-[13px]">
          <summary className="font-medium">
            {models.find((m) => m.selected)?.name} model, chosen by backtest
          </summary>
          <p className="mt-2 max-w-[75ch] text-muted-foreground">
            Each model forecast {horizon_weeks} weeks from {backtest_origins} past dates, seeing
            only earlier data. The lowest error wins. {query.data.interval_note}
          </p>
          <table className="mt-3 w-full max-w-xl">
            <thead className="text-left text-muted-foreground">
              <tr>
                <th className="py-1 font-medium">Model</th>
                <th className="py-1 text-right font-medium">Error (WAPE)</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {models.map((m) => (
                <tr key={m.name}>
                  <td className="py-1.5">
                    {m.name}
                    {m.selected && <span className="ml-2 text-success">Used</span>}
                    <span className="block text-muted-foreground">{m.description}</span>
                  </td>
                  <td className="py-1.5 text-right align-top tabular-nums">
                    {formatValue(m.wape, "percent")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="mt-3 max-w-[75ch] list-disc space-y-1 pl-4 text-muted-foreground">
            {query.data.limitations.map((l) => (
              <li key={l}>{l}</li>
            ))}
          </ul>
        </details>
      }
    >
      <div className="h-72 pr-4 pb-3">
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 8, right: 8, left: 4 }}>
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis
              dataKey="week_end"
              tickFormatter={formatShortDay}
              tick={axisTick}
              tickLine={false}
              axisLine={false}
              minTickGap={32}
            />
            <YAxis
              tickFormatter={formatCompact}
              tick={axisTick}
              tickLine={false}
              axisLine={false}
              width={62}
            />
            <Tooltip
              cursor={{ stroke: "var(--muted-foreground)", strokeOpacity: 0.4 }}
              content={({ active, payload }) => {
                const p = payload?.[0]?.payload as Point | undefined;
                if (!active || !p) return null;
                return (
                  <ChartTooltip
                    title={`Week ending ${formatDay(p.week_end)}`}
                    rows={
                      p.actual !== null
                        ? [{ label: "Actual", value: money(p.actual), color: COLOR }]
                        : [
                            { label: "Forecast", value: money(p.forecast), color: COLOR },
                            { label: "80% range", value: `${money(p.low)} – ${money(p.high)}` },
                          ]
                    }
                  />
                );
              }}
            />
            <Area
              dataKey="band"
              stroke="none"
              fill={COLOR}
              fillOpacity={0.12}
              activeDot={false}
              animationDuration={500}
            />
            <Line
              dataKey="actual"
              stroke={COLOR}
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, stroke: "var(--card)", strokeWidth: 2 }}
              animationDuration={500}
            />
            <Line
              dataKey="forecast"
              stroke={COLOR}
              strokeWidth={2}
              strokeDasharray="5 4"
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
