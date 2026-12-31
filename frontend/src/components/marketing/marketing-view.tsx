"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";

import { ChannelCard } from "@/components/dashboard/channel-card";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Bar, Cell, Head, Table } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatSpan, formatValue } from "@/lib/format";
import type { Breakdown, Marketing, SpendResponse } from "@/lib/types";
import { cn } from "@/lib/utils";

const money = (value: number) => formatValue(value, "currency");

export function MarketingView() {
  const end = useSearchParams().get("end") ?? "";
  const query = end ? `?${new URLSearchParams({ end })}` : "";
  const marketing = useQuery({
    queryKey: ["marketing", end],
    queryFn: () => api<Marketing>(`/marketing${query}`),
    placeholderData: keepPreviousData,
  });
  const channels = useQuery({
    queryKey: ["dashboard", "breakdown", query],
    queryFn: () => api<Breakdown>(`/dashboard/breakdown${query}`),
    placeholderData: keepPreviousData,
  });
  const data = marketing.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-xl font-semibold">Marketing Intelligence</h1>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            What campaigns returned, and what more budget would probably bring
          </p>
        </div>
        {data && (
          <label className="flex items-center gap-2 text-[13px] text-muted-foreground">
            As of
            <Input
              type="date"
              className="h-9 w-auto text-foreground"
              value={end || data.as_of}
              min={data.history.start}
              max={data.history.end}
              onChange={(e) =>
                e.target.value &&
                window.history.replaceState(
                  null,
                  "",
                  `?${new URLSearchParams({ end: e.target.value })}`,
                )
              }
            />
          </label>
        )}
      </div>
      <div
        aria-busy={marketing.isPlaceholderData}
        className={cn("space-y-4 transition-opacity", marketing.isPlaceholderData && "opacity-60")}
      >
        <NextDollar data={data} error={marketing.error} retry={marketing.refetch} />
        <Campaigns data={data} error={marketing.error} retry={marketing.refetch} />
        <ChannelCard query={channels} />
      </div>
    </div>
  );
}

interface CardState {
  data: Marketing | undefined;
  error: Error | null;
  retry: () => void;
}

// One wide range must not squeeze the others flat, so the scale stops here and says so.
const LOW = -1;
const HIGH = 3;
const place = (value: number) =>
  ((Math.min(Math.max(value, LOW), HIGH) - LOW) / (HIGH - LOW)) * 100;
const VERDICT: Record<SpendResponse["verdict"], string> = {
  "room to grow": "Room to grow",
  "past the useful level": "Past its useful level",
  unclear: "Too uncertain to say",
};

function NextDollar({ data, error, retry }: CardState) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title="What the next ad dollar would return"
        description="Estimated gross profit per extra dollar, with its 90% range. Below $1 it costs more than it earns."
      />
      {!data ? (
        <QueryState error={error} retry={retry} className="h-56" />
      ) : data.response.length === 0 ? (
        <p className="px-5 pb-5 text-sm text-muted-foreground">
          This needs at least 40 weeks of ad spend.
        </p>
      ) : (
        <>
          <Table label="Return on the next ad dollar by channel">
            <thead className="border-b text-muted-foreground">
              <tr>
                <th scope="col" className="py-2 text-left font-medium">
                  Channel
                </th>
                <th scope="col" className="w-1/2 min-w-64 py-2 pl-4 font-medium">
                  <span className="sr-only">Range</span>
                  <span aria-hidden className="relative block h-4 font-normal">
                    {[-1, 0, 1, 2, 3].map((tick) => (
                      <span
                        key={tick}
                        className="absolute -translate-x-1/2"
                        style={{ left: `${place(tick)}%` }}
                      >
                        {tick < 0 ? `−$${-tick}` : `$${tick}`}
                      </span>
                    ))}
                  </span>
                </th>
                <th scope="col" className="py-2 pl-6 text-right font-medium">
                  Next dollar
                </th>
                <th scope="col" className="py-2 pl-4 text-right font-medium whitespace-nowrap">
                  Average dollar
                </th>
                <th scope="col" className="py-2 pl-4 text-left font-medium">
                  Reading
                </th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {data.response.map((row) => (
                <tr key={row.channel}>
                  <td className="py-3 whitespace-nowrap">{row.channel}</td>
                  <td className="py-3 pl-4">
                    <span aria-hidden className="relative block h-4">
                      <span
                        className="absolute inset-y-[-0.75rem] border-l border-dashed border-muted-foreground"
                        style={{ left: `${place(1)}%` }}
                      />
                      <span
                        className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-[var(--chart-1)] opacity-40"
                        style={{
                          left: `${place(row.low)}%`,
                          right: `${100 - place(row.high)}%`,
                        }}
                      />
                      <span
                        className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[var(--chart-1)] ring-2 ring-card"
                        style={{ left: `${place(row.next_dollar)}%` }}
                      />
                    </span>
                  </td>
                  <Cell className="py-3 pl-6">
                    {money(row.next_dollar)}
                    <span className="block whitespace-nowrap text-muted-foreground">
                      {money(row.low)} to {money(row.high)}
                    </span>
                  </Cell>
                  <Cell className="py-3">{money(row.average_return)}</Cell>
                  <Cell className="py-3 text-left whitespace-nowrap">{VERDICT[row.verdict]}</Cell>
                </tr>
              ))}
            </tbody>
          </Table>
          <details className="border-t px-5 py-3 text-[13px]">
            <summary className="font-medium">How this is estimated, and its limits</summary>
            <p className="mt-2 max-w-[75ch] text-muted-foreground">
              For each channel, {data.response[0].weeks} weeks of orders are compared with that
              week&apos;s spend. Orders from channels without ads stand in for overall demand, so a
              busy season is not credited to the ads. The scale stops at −$1 and $3.
            </p>
            <ul className="mt-2 max-w-[75ch] list-disc space-y-1 pl-4 text-muted-foreground">
              {data.limitations.map((limit) => (
                <li key={limit}>{limit}</li>
              ))}
            </ul>
          </details>
        </>
      )}
    </Card>
  );
}

const PACE = {
  "on track": "On track",
  over: "Heading over budget",
  under: "Heading under budget",
  ended: "Ended",
};

function Campaigns({ data, error, retry }: CardState) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title="Campaigns"
        description="The last 12 months, newest first, with everything sold and spent up to this date"
      />
      {data ? (
        <div className="max-h-[32rem] overflow-y-auto">
          <Table label="Campaigns">
            <Head
              columns={[
                "Campaign",
                "Budget used",
                "Pace",
                "Orders",
                "Net revenue",
                "ROAS",
                "Left after ads",
              ]}
              text={["Pace"]}
            />
            <tbody className="divide-y">
              {data.campaigns.map((row) => (
                <tr key={row.id}>
                  <td className="py-2 align-top">
                    <span className="font-medium whitespace-nowrap">{row.name}</span>
                    <span className="block whitespace-nowrap text-muted-foreground">
                      {formatSpan(row)}
                    </span>
                  </td>
                  <Cell className="min-w-40">
                    {money(row.spend)}{" "}
                    <span className="text-muted-foreground">of {money(row.budget)}</span>
                    <span className="mt-1.5 block">
                      <Bar share={row.budget ? row.spend / row.budget : 0} />
                    </span>
                  </Cell>
                  <Cell className="text-left whitespace-nowrap">
                    {PACE[row.pace]}
                    {row.pace !== "ended" && (
                      <span className="block text-muted-foreground">
                        {money(row.projected_spend)} by the end
                      </span>
                    )}
                  </Cell>
                  <Cell>{formatValue(row.orders, "number")}</Cell>
                  <Cell>{money(row.net_revenue)}</Cell>
                  <Cell>{row.roas === null ? "—" : formatValue(row.roas, "ratio")}</Cell>
                  <Cell className={row.contribution < 0 ? "text-destructive" : undefined}>
                    {money(row.contribution)}
                  </Cell>
                </tr>
              ))}
            </tbody>
          </Table>
        </div>
      ) : (
        <QueryState error={error} retry={retry} className="h-72" />
      )}
    </Card>
  );
}
