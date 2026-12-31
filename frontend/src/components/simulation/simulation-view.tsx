"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import {
  Bar as ChartBar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { axisTick, ChartCard, ChartTooltip } from "@/components/dashboard/chart-card";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Figures } from "@/components/ui/figures";
import { Cell, Head, Table } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatCompact, formatSpan, formatTile, formatValue } from "@/lib/format";
import type { Outcome, Scenario, Simulation, Unit } from "@/lib/types";
import { cn } from "@/lib/utils";

const START: Scenario = {
  ad_budget: 0,
  price: 0,
  conversion: 0,
  staffing: 0,
  acquisition_cost: 0,
  retention: 0,
  operating_expenses: 0,
  price_response: -1.2,
  ad_response: 0.3,
};
type Key = keyof Scenario;
const LEVERS: { key: Key; label: string; min: number; max: number; hint?: string }[] = [
  { key: "ad_budget", label: "Advertising budget", min: -1, max: 2 },
  { key: "price", label: "Product prices", min: -0.3, max: 0.3 },
  { key: "conversion", label: "Conversion rate", min: -0.5, max: 0.5 },
  { key: "retention", label: "Repeat orders", min: -0.5, max: 0.5, hint: "Customer retention" },
  {
    key: "acquisition_cost",
    label: "Acquisition cost",
    min: -0.5,
    max: 1,
    hint: "Per ad customer, before any budget change",
  },
  { key: "staffing", label: "Staffing expenses", min: -0.5, max: 0.5 },
  { key: "operating_expenses", label: "Other operating expenses", min: -0.5, max: 0.5 },
];

const money = (value: number) => formatValue(value, "currency");
const percent = (value: number) => formatValue(value, "percent");

/** Round amounts to label, at most seven of them. */
function roundTicks(low: number, high: number) {
  const power = 10 ** Math.floor(Math.log10((high - low) / 7));
  const step = power * ([1, 2, 5].find((n) => (high - low) / (n * power) <= 7) ?? 10);
  const ticks = [];
  for (let tick = Math.ceil(low / step) * step; tick <= high; tick += step) ticks.push(tick);
  return ticks;
}

const signed = (value: number) =>
  value === 0 ? "No change" : `${value > 0 ? "+" : "−"}${Math.round(Math.abs(value) * 100)}%`;

export function SimulationView() {
  const [scenario, setScenario] = useState(START);
  const [asked, setAsked] = useState(START);
  // Wait for the slider to settle before asking the server.
  useEffect(() => {
    const timer = setTimeout(() => setAsked(scenario), 200);
    return () => clearTimeout(timer);
  }, [scenario]);
  const query = useQuery({
    queryKey: ["simulation", asked],
    queryFn: () => api<Simulation>("/simulation", { method: "POST", body: asked }),
    placeholderData: keepPreviousData,
  });
  const set = (key: Key) => (value: number) => setScenario((old) => ({ ...old, [key]: value }));
  const data = query.data;
  const waiting = scenario !== asked || query.isPlaceholderData;
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Simulation Lab</h1>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          Replays the recorded year with different decisions. Nothing here changes your business
          records.
        </p>
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-[20rem_minmax(0,1fr)]">
        <Card className="xl:sticky xl:top-4">
          <CardHeader title="Your scenario" description="Change against the recorded year">
            <Button
              variant="ghost"
              size="sm"
              className="-mt-1 -mr-2"
              onClick={() => setScenario(START)}
            >
              <RotateCcw />
              Reset
            </Button>
          </CardHeader>
          <div className="space-y-4 px-5 pb-4">
            {LEVERS.map(({ key, ...lever }) => (
              <Slider
                key={key}
                {...lever}
                step={0.01}
                value={scenario[key]}
                shown={signed(scenario[key])}
                onChange={set(key)}
              />
            ))}
          </div>
          <div className="space-y-4 border-t px-5 py-4">
            <p className="text-[13px] text-muted-foreground">
              Assumptions. Your records can&apos;t settle these, so adjust them if you know better.
            </p>
            <Slider
              label="Response to price"
              hint="Change in orders when prices rise 1%"
              min={-3}
              max={0}
              step={0.1}
              value={scenario.price_response}
              shown={`${scenario.price_response.toFixed(1)}%`.replace("-", "−")}
              onChange={set("price_response")}
            />
            <Slider
              label="Response to ad budget"
              hint="Change in ad customers when the budget rises 1%"
              min={0.05}
              max={1}
              step={0.05}
              value={scenario.ad_response}
              shown={`${scenario.ad_response.toFixed(2)}%`}
              onChange={set("ad_response")}
            />
          </div>
        </Card>
        {!data ? (
          <Card>
            <QueryState error={query.error} retry={query.refetch} className="h-96" />
          </Card>
        ) : (
          <div
            aria-busy={waiting}
            className={cn("min-w-0 space-y-4 transition-opacity", waiting && "opacity-60")}
          >
            {query.error && (
              <p role="alert" className="text-sm text-destructive">
                {query.error.message}
              </p>
            )}
            <Results data={data} />
          </div>
        )}
      </div>
    </div>
  );
}

function Slider({
  label,
  hint,
  min,
  max,
  step,
  value,
  shown,
  onChange,
}: {
  label: string;
  hint?: string;
  min: number;
  max: number;
  step: number;
  value: number;
  shown: string;
  onChange: (value: number) => void;
}) {
  return (
    <label className="block text-[13px]">
      <span className="flex justify-between gap-3">
        {label}
        <span className="font-medium tabular-nums">{shown}</span>
      </span>
      {hint && <span className="block text-muted-foreground">{hint}</span>}
      <input
        type="range"
        aria-label={label}
        aria-valuetext={shown}
        className="slider mt-1.5"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </label>
  );
}

const ROWS: { key: keyof Outcome; label: string; unit: Unit }[] = [
  { key: "orders", label: "Orders", unit: "number" },
  { key: "new_customers", label: "New customers", unit: "number" },
  { key: "cost_per_paid_customer", label: "Ad spend per ad customer", unit: "currency" },
  { key: "net_revenue", label: "Net revenue", unit: "currency" },
  { key: "cost_of_goods", label: "Cost of goods", unit: "currency" },
  { key: "ad_spend", label: "Ad spend", unit: "currency" },
  { key: "staffing", label: "Staffing", unit: "currency" },
  { key: "other_expenses", label: "Other operating expenses", unit: "currency" },
  { key: "profit", label: "Operating profit", unit: "currency" },
  { key: "break_even_orders", label: "Orders needed to break even", unit: "number" },
  { key: "break_even_revenue", label: "Revenue needed to break even", unit: "currency" },
];

function Results({ data }: { data: Simulation }) {
  const { recorded, scenario, profit_range: profit, revenue_range: revenue } = data;
  const show = (value: number | null, unit: Unit) =>
    value === null ? "—" : formatValue(unit === "number" ? Math.round(value) : value, unit);
  const bins = data.histogram.map((bin) => ({ ...bin, middle: (bin.start + bin.end) / 2 }));
  const largest = Math.max(
    ...data.sensitivity.flatMap((s) => [Math.abs(s.decrease), Math.abs(s.increase)]),
    1,
  );
  return (
    <>
      <Figures
        items={[
          {
            label: "Projected profit",
            value: formatTile(scenario.profit, "currency"),
            note: `Recorded year: ${formatTile(recorded.profit, "currency")}`,
            testId: "projected-profit",
          },
          {
            label: "Projected revenue",
            value: formatTile(scenario.net_revenue, "currency"),
            note: `Recorded year: ${formatTile(recorded.net_revenue, "currency")}`,
          },
          {
            label: "Return on added spending",
            value:
              data.return_on_added === null ? "—" : percent(data.return_on_added).replace("-", "−"),
            note:
              data.return_on_added === null
                ? "This scenario adds no spending"
                : `All changes together: ${formatTile(data.added_profit, "currency")} added profit, ${formatTile(data.added_spending, "currency")} added spending`,
          },
          {
            label: "Chance of a loss",
            value: percent(data.chance_of_loss),
            note:
              data.chance_of_gain === null
                ? "Even with nothing changed"
                : `${percent(data.chance_of_gain)} chance of beating no change`,
          },
        ]}
      />

      <ChartCard
        title="Range of possible profit"
        description={`${data.draws.toLocaleString("en-US")} simulated years, each with its own luck on demand, repeat buying, costs and responses`}
        table={{
          columns: ["Profit from", "To", "Share of years"],
          rows: bins.map((b) => [money(b.start), money(b.end), percent(b.share)]),
        }}
        footer={
          <Table label="Worst, middle and best cases">
            <Head columns={["", "Profit", "Revenue"]} />
            <tbody className="divide-y">
              {(
                [
                  ["Bad case", "1 year in 20 is worse", "low"],
                  ["Middle", "Half the years are better", "middle"],
                  ["Good case", "1 year in 20 is better", "high"],
                ] as const
              ).map(([label, note, key]) => (
                <tr key={key}>
                  <td className="py-2">
                    {label} <span className="text-muted-foreground">({note})</span>
                  </td>
                  <Cell className="whitespace-nowrap">{money(profit[key])}</Cell>
                  <Cell>{money(revenue[key])}</Cell>
                </tr>
              ))}
            </tbody>
          </Table>
        }
      >
        <div className="h-64 pr-4 pb-3">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={bins} barCategoryGap={1} margin={{ top: 20, right: 8, left: 4 }}>
              <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
              <XAxis
                dataKey="middle"
                type="number"
                domain={[bins[0].start, bins[bins.length - 1].end]}
                ticks={roundTicks(bins[0].start, bins[bins.length - 1].end)}
                tickFormatter={formatCompact}
                tick={axisTick}
                tickLine={false}
                axisLine={false}
                minTickGap={28}
              />
              <YAxis
                tickFormatter={(v: number) => `${Number((v * 100).toFixed(1))}%`}
                tick={axisTick}
                tickLine={false}
                axisLine={false}
                width={44}
              />
              <Tooltip
                cursor={{ fill: "var(--muted)", fillOpacity: 0.6 }}
                content={({ active, payload }) => {
                  const bin = payload?.[0]?.payload as (typeof bins)[number] | undefined;
                  if (!active || !bin) return null;
                  return (
                    <ChartTooltip
                      title={`${formatCompact(bin.start)} to ${formatCompact(bin.end)}`}
                      rows={[{ label: "Share of years", value: percent(bin.share) }]}
                    />
                  );
                }}
              />
              <ChartBar
                dataKey="share"
                fill="var(--chart-1)"
                radius={[3, 3, 0, 0]}
                barSize={14}
                isAnimationActive={false}
              />
              <ReferenceLine
                x={0}
                stroke="var(--foreground)"
                strokeOpacity={0.7}
                label={{ value: "Break even", position: "top", ...axisTick }}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>

      <Card className="min-w-0">
        <CardHeader
          title="Recorded year and scenario"
          description={`Recorded figures cover ${formatSpan(data.history)}. The scenario is hypothetical.`}
        />
        <Table label="Recorded year and scenario">
          <Head columns={["", "Recorded", "Scenario", "Difference"]} />
          <tbody className="divide-y">
            {ROWS.map(({ key, label, unit }) => {
              const [before, after] = [recorded[key], scenario[key]];
              const change = before !== null && after !== null ? after - before : null;
              return (
                <tr key={key} className={key === "profit" ? "font-semibold" : undefined}>
                  <td className="py-2">{label}</td>
                  <Cell>{show(before, unit)}</Cell>
                  <Cell>{show(after, unit)}</Cell>
                  <Cell className="font-normal text-muted-foreground">
                    {change === null || Math.abs(change) < 0.5
                      ? "—"
                      : `${change > 0 ? "+" : "−"}${show(Math.abs(change), unit)}`}
                  </Cell>
                </tr>
              );
            })}
          </tbody>
        </Table>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="What matters most"
          description="Change in projected profit when one input alone moves 10% from your scenario"
        />
        <ul className="flex flex-wrap gap-x-5 px-5 pb-1 text-[13px] text-muted-foreground">
          {(["10% lower", "10% higher"] as const).map((label, i) => (
            <li key={label} className="flex items-center gap-2">
              <span
                aria-hidden
                className="size-2.5 rounded-sm"
                style={{ background: `var(--chart-${i ? 1 : 3})` }}
              />
              {label}
            </li>
          ))}
        </ul>
        <Table label="Sensitivity of profit">
          <thead className="border-b text-muted-foreground">
            <tr>
              <th scope="col" className="py-2 text-left font-medium">
                Input
              </th>
              <th scope="col" className="w-1/2 min-w-48 py-2">
                <span className="sr-only">Size</span>
              </th>
              <th scope="col" className="py-2 pl-4 text-right font-medium whitespace-nowrap">
                10% lower
              </th>
              <th scope="col" className="py-2 pl-4 text-right font-medium whitespace-nowrap">
                10% higher
              </th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {data.sensitivity.map((row) => (
              <tr key={row.key}>
                <td className="py-2 whitespace-nowrap">{row.label}</td>
                <td className="py-2 pl-4" aria-hidden>
                  <span className="relative block h-5">
                    {[row.decrease, row.increase].map((value, i) => (
                      <span
                        key={i}
                        className="absolute h-2 rounded-[2px]"
                        style={{
                          top: i ? "0.7rem" : 0,
                          width: `${(Math.abs(value) / largest) * 50}%`,
                          [value < 0 ? "right" : "left"]: "50%",
                          background: `var(--chart-${i ? 1 : 3})`,
                        }}
                      />
                    ))}
                    <span className="absolute inset-y-0 left-1/2 border-l border-muted-foreground" />
                  </span>
                </td>
                <Cell>{formatCompact(row.decrease)}</Cell>
                <Cell>{formatCompact(row.increase)}</Cell>
              </tr>
            ))}
          </tbody>
        </Table>
      </Card>

      <Card className="min-w-0">
        <CardHeader
          title="Assumptions and uncertainty"
          description="Every input the simulated years vary, and where its range comes from"
        />
        <Table label="Assumptions">
          <Head
            columns={["Input", "In your scenario", "Drawn from", "Source of the range"]}
            text={["In your scenario", "Drawn from", "Source of the range"]}
          />
          <tbody className="divide-y">
            {data.assumptions.map((a) => (
              <tr key={a.label}>
                <td className="py-2 align-top font-medium whitespace-nowrap">{a.label}</td>
                <Cell className="min-w-44 text-left">{a.value}</Cell>
                <Cell className="min-w-44 text-left">{a.distribution}</Cell>
                <Cell className="min-w-56 text-left text-muted-foreground">
                  <span className="text-foreground">
                    {a.origin === "measured" ? "Measured." : "Assumed."}
                  </span>{" "}
                  {a.reason}
                </Cell>
              </tr>
            ))}
          </tbody>
        </Table>
        <ul className="max-w-[80ch] list-disc space-y-1 px-5 pb-5 pl-9 text-[13px] text-muted-foreground">
          {data.limitations.map((limit) => (
            <li key={limit}>{limit}</li>
          ))}
        </ul>
      </Card>
    </>
  );
}
