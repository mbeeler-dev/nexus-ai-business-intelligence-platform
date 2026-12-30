"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { axisTick, ChartCard, ChartTooltip } from "@/components/dashboard/chart-card";
import { Card, QueryState } from "@/components/ui/card";
import { formatCompact, formatValue } from "@/lib/format";
import type { Breakdown, ChannelRow } from "@/lib/types";

const EARNED = "var(--chart-2)";
const SPENT = "var(--chart-3)";

export function ChannelCard({
  query,
  className,
}: {
  query: UseQueryResult<Breakdown>;
  className?: string;
}) {
  if (!query.data)
    return (
      <Card className={className}>
        <QueryState error={query.error} retry={query.refetch} className="h-72" />
      </Card>
    );
  const { channels } = query.data;
  const money = (value: number) => formatValue(value, "currency");
  return (
    <ChartCard
      title="What each channel earns and costs"
      description="Gross profit from the channel's orders against its ad spend"
      className={className}
      legend={[
        { label: "Gross profit", color: EARNED },
        { label: "Ad spend", color: SPENT },
      ]}
      table={{
        columns: ["Channel", "Orders", "Conversion", "Revenue", "Gross profit", "Ad spend", "ROAS"],
        rows: channels.map((c) => [
          c.channel,
          formatValue(c.orders, "number"),
          c.conversion_rate === null ? "—" : formatValue(c.conversion_rate, "percent"),
          money(c.net_revenue),
          money(c.gross_profit),
          money(c.ad_spend),
          c.roas === null ? "—" : formatValue(c.roas, "ratio"),
        ]),
      }}
    >
      {/* Seven channel names need this width; phones scroll the chart sideways. */}
      <div className="overflow-x-auto" tabIndex={0} role="group" aria-label="Channel chart">
        <div className="h-[22rem] min-w-[34rem] pr-4 pb-3">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={channels} barGap={2} margin={{ top: 8, right: 8, left: 4 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis
                dataKey="channel"
                tick={axisTick}
                tickLine={false}
                axisLine={false}
                interval={0}
              />
              <YAxis
                tickFormatter={formatCompact}
                tick={axisTick}
                tickLine={false}
                axisLine={false}
                width={62}
              />
              <Tooltip
                cursor={{ fill: "var(--muted)", fillOpacity: 0.6 }}
                content={({ active, payload }) => {
                  const row = payload?.[0]?.payload as ChannelRow | undefined;
                  if (!active || !row) return null;
                  return (
                    <ChartTooltip
                      title={row.channel}
                      rows={[
                        { label: "Gross profit", value: money(row.gross_profit), color: EARNED },
                        { label: "Ad spend", value: money(row.ad_spend), color: SPENT },
                        { label: "Left after ads", value: money(row.contribution) },
                      ]}
                    />
                  );
                }}
              />
              <Bar
                dataKey="gross_profit"
                fill={EARNED}
                radius={[4, 4, 0, 0]}
                maxBarSize={24}
                animationDuration={500}
              />
              <Bar
                dataKey="ad_spend"
                fill={SPENT}
                radius={[4, 4, 0, 0]}
                maxBarSize={24}
                animationDuration={500}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </ChartCard>
  );
}
