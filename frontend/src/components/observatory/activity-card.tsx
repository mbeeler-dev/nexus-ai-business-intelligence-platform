"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { axisTick, ChartCard, ChartTooltip } from "@/components/dashboard/chart-card";
import { formatDay, formatShortDay } from "@/lib/format";
import type { Observatory } from "@/lib/types";

const DONE = "var(--chart-1)";
const FAILED = "var(--chart-3)";

export function ActivityCard({ daily }: { daily: Observatory["daily"] }) {
  const quiet = daily.every((day) => !day.completed && !day.failed);
  return (
    <ChartCard
      title="Work per day"
      description="Answers, agent tasks and workflow steps, by UTC day"
      legend={[
        { label: "Succeeded", color: DONE },
        { label: "Failed", color: FAILED },
      ]}
      table={{
        columns: ["Day", "Succeeded", "Failed", "Tokens"],
        rows: daily.map((d) => [
          formatDay(d.day),
          String(d.completed),
          String(d.failed),
          d.tokens.toLocaleString("en-US"),
        ]),
      }}
    >
      {quiet ? (
        <p className="grid h-56 place-items-center px-5 text-sm text-muted-foreground">
          Nothing has run yet. Ask the assistant a question to see it here.
        </p>
      ) : (
        <div className="h-56 pr-4 pb-3">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={daily} margin={{ top: 8, right: 8, left: 4 }} maxBarSize={24}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis
                dataKey="day"
                tickFormatter={formatShortDay}
                tick={axisTick}
                tickLine={false}
                axisLine={false}
                minTickGap={28}
              />
              <YAxis
                tick={axisTick}
                tickLine={false}
                axisLine={false}
                allowDecimals={false}
                width={40}
              />
              <Tooltip
                cursor={{ fill: "var(--muted)" }}
                content={({ active, payload }) => {
                  const day = payload?.[0]?.payload as Observatory["daily"][number] | undefined;
                  if (!active || !day) return null;
                  return (
                    <ChartTooltip
                      title={formatDay(day.day)}
                      rows={[
                        { label: "Succeeded", value: String(day.completed), color: DONE },
                        { label: "Failed", value: String(day.failed), color: FAILED },
                        { label: "Tokens", value: day.tokens.toLocaleString("en-US") },
                      ]}
                    />
                  );
                }}
              />
              {/* The card-coloured outline keeps a gap between the two parts of a bar. */}
              <Bar
                dataKey="completed"
                stackId="day"
                fill={DONE}
                stroke="var(--card)"
                animationDuration={500}
              />
              <Bar
                dataKey="failed"
                stackId="day"
                fill={FAILED}
                stroke="var(--card)"
                radius={[4, 4, 0, 0]}
                animationDuration={500}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </ChartCard>
  );
}
