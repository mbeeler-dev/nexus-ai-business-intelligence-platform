"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { AskBar } from "@/components/dashboard/ask-bar";
import { CategoryCard } from "@/components/dashboard/category-card";
import { ChannelCard } from "@/components/dashboard/channel-card";
import { Decisions } from "@/components/dashboard/decisions";
import { ForecastCard } from "@/components/dashboard/forecast-card";
import { Insights } from "@/components/dashboard/insights";
import { MetricStrip } from "@/components/dashboard/metric-strip";
import { PerformanceCard } from "@/components/dashboard/performance-card";
import { type Range, RANGES, useFilters } from "@/components/dashboard/use-filters";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { api, useDataProfile } from "@/lib/api";
import { formatSpan } from "@/lib/format";
import type { Breakdown, Forecast, Insights as InsightsData, Series, Summary } from "@/lib/types";
import { cn } from "@/lib/utils";

function useDashboard<T>(name: string, query: string, enabled: boolean) {
  return useQuery({
    queryKey: ["dashboard", name, query],
    queryFn: () => api<T>(`/dashboard/${name}${query}`),
    enabled,
    // Old figures stay on screen, dimmed, while a new range loads.
    placeholderData: keepPreviousData,
  });
}

export function CommandCenter() {
  const { range, start, end, compare, history, update } = useFilters();
  const profile = useDataProfile();
  const query = `?${new URLSearchParams({ start, end, compare })}`;
  const ready = Boolean(history);
  const summary = useDashboard<Summary>("summary", query, ready);
  const series = useDashboard<Series>("series", query, ready);
  const breakdown = useDashboard<Breakdown>("breakdown", query, ready);
  const insights = useDashboard<InsightsData>("insights", `?end=${end}`, ready);
  const forecast = useDashboard<Forecast>("forecast", "", ready);

  if (profile.data && !profile.data.history) {
    return (
      <p className="py-10 text-muted-foreground">
        This workspace has no orders yet, so there is nothing to calculate.
      </p>
    );
  }
  const shown = summary.data;
  const loading = [summary, series, breakdown, insights].some((q) => q.isPlaceholderData);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-xl font-semibold">Command Center</h1>
          <p className="mt-0.5 min-h-5 text-[13px] text-muted-foreground" data-testid="period">
            {shown && formatSpan(shown.period)}
            {shown?.comparison_period && `, compared with ${formatSpan(shown.comparison_period)}`}
            {shown && !shown.comparison_period && ". Not enough earlier history to compare."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {range === "custom" && history && (
            <div className="flex items-center gap-2">
              <Input
                type="date"
                aria-label="Start date"
                className="h-9 w-auto"
                value={start}
                min={history.start}
                max={end}
                onChange={(e) => e.target.value && update({ start: e.target.value })}
              />
              <Input
                type="date"
                aria-label="End date"
                className="h-9 w-auto"
                value={end}
                min={start}
                max={history.end}
                onChange={(e) => e.target.value && update({ end: e.target.value })}
              />
            </div>
          )}
          <Segmented<Range>
            label="Date range"
            value={range}
            onChange={(value) =>
              update(value === "custom" ? { range: value, start, end } : { range: value })
            }
            options={RANGES.map(({ value, label }) => ({ value, label }))}
          />
          <Segmented
            label="Compare with"
            value={compare}
            onChange={(value) => update({ compare: value })}
            options={[
              { value: "year", label: "vs last year" },
              { value: "previous", label: "vs previous" },
            ]}
          />
        </div>
      </div>

      <AskBar />

      <div
        aria-busy={loading}
        className={cn("space-y-4 transition-opacity", loading && "opacity-60")}
      >
        <MetricStrip query={summary} />
        <div className="grid gap-4 xl:grid-cols-3">
          <PerformanceCard query={series} className="xl:col-span-2" />
          <Insights query={insights} />
          <ChannelCard query={breakdown} className="xl:col-span-2" />
          <CategoryCard query={breakdown} />
          <ForecastCard query={forecast} className="xl:col-span-2" />
          <Decisions />
        </div>
      </div>

      <Card className="px-5 py-4 text-sm text-muted-foreground">
        <h2 className="font-semibold text-foreground">Agents, approvals and workflows</h2>
        <p className="mt-1 max-w-[75ch]">
          Not running yet. Agents and approvals arrive in phase 3 and workflows in phase 5. Their
          status and time savings will appear here once there are real runs to count.
        </p>
      </Card>
    </div>
  );
}
