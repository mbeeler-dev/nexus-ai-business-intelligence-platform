"use client";

import { useQuery } from "@tanstack/react-query";

import { ForecastCard } from "@/components/dashboard/forecast-card";
import { PerformanceCard } from "@/components/dashboard/performance-card";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Cell, Head, Table } from "@/components/ui/table";
import { api, useDataProfile } from "@/lib/api";
import { formatMonth, formatSpan, formatValue } from "@/lib/format";
import type { Anomalies, Forecast, Series, Statement } from "@/lib/types";
import { cn } from "@/lib/utils";

export function FinanceView() {
  const history = useDataProfile().data?.history;
  const statement = useQuery({
    queryKey: ["statement"],
    queryFn: () => api<Statement>("/finance/statement"),
  });
  const anomalies = useQuery({
    queryKey: ["anomalies"],
    queryFn: () => api<Anomalies>("/finance/anomalies"),
  });
  const span = history ? `?${new URLSearchParams({ start: history.start, end: history.end })}` : "";
  const series = useQuery({
    queryKey: ["dashboard", "series", span],
    queryFn: () => api<Series>(`/dashboard/series${span}`),
    enabled: Boolean(history),
  });
  const forecast = useQuery({
    queryKey: ["dashboard", "forecast", ""],
    queryFn: () => api<Forecast>("/dashboard/forecast"),
  });
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Financial Intelligence</h1>
        <p className="mt-0.5 text-[13px] text-muted-foreground">
          Profit and loss by month, unusual costs, and what comes next
        </p>
      </div>
      <StatementCard data={statement.data} error={statement.error} retry={statement.refetch} />
      <AnomalyCard data={anomalies.data} error={anomalies.error} retry={anomalies.refetch} />
      <div className="grid gap-4 xl:grid-cols-2">
        <PerformanceCard query={series} />
        <ForecastCard query={forecast} />
      </div>
    </div>
  );
}

interface CardState<T> {
  data: T | undefined;
  error: Error | null;
  retry: () => void;
}

function StatementCard({ data, error, retry }: CardState<Statement>) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title="Profit and loss"
        description="The last 12 months, in whole dollars. Costs are negative."
      />
      {data ? (
        <Table label="Profit and loss by month">
          <Head columns={["", ...data.months.map(formatMonth)]} />
          <tbody>
            {data.lines.map((line) => (
              <tr
                key={line.label}
                className={cn(
                  line.kind === "total" && "border-t font-semibold",
                  line.kind === "share" && "text-muted-foreground",
                )}
              >
                <th
                  scope="row"
                  className={cn(
                    "sticky left-0 z-10 bg-card py-1.5 pr-2 text-left whitespace-nowrap",
                    line.kind !== "total" && "font-normal",
                  )}
                >
                  {line.label}
                </th>
                {line.values.map((value, i) => (
                  <Cell
                    key={data.months[i]}
                    className={cn(
                      "py-1.5 whitespace-nowrap",
                      line.kind === "total" && (value ?? 0) < 0 && "text-destructive",
                    )}
                  >
                    {value === null
                      ? "—"
                      : line.kind === "share"
                        ? formatValue(value, "percent").replace("-", "−")
                        : Math.round(value).toLocaleString("en-US").replace("-", "−")}
                  </Cell>
                ))}
              </tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <QueryState error={error} retry={retry} className="h-96" />
      )}
    </Card>
  );
}

function AnomalyCard({ data, error, retry }: CardState<Anomalies>) {
  return (
    <Card className="min-w-0">
      <CardHeader
        title="Unusual costs and weeks"
        description={data && `${formatSpan(data.period)}. ${data.rule}`}
      />
      {!data ? (
        <QueryState error={error} retry={retry} className="h-56" />
      ) : (
        <>
          {data.findings.length ? (
            <Table label="Unusual costs and weeks">
              <Head
                columns={["What", "When", "Actual", "Expected", "Difference", "Compared with"]}
                text={["When", "Compared with"]}
              />
              <tbody className="divide-y">
                {data.findings.map((f) => (
                  <tr key={`${f.subject}${f.start}`}>
                    <td className="py-2 font-medium whitespace-nowrap">{f.subject}</td>
                    <Cell className="text-left whitespace-nowrap">{formatSpan(f)}</Cell>
                    <Cell>{formatValue(f.actual, f.unit)}</Cell>
                    <Cell>{formatValue(Math.round(f.expected), f.unit)}</Cell>
                    <Cell>
                      {f.change > 0 ? "+" : "−"}
                      {formatValue(Math.abs(f.change), "percent")}
                    </Cell>
                    <Cell className="min-w-52 text-left text-muted-foreground">{f.basis}</Cell>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : (
            <p className="px-5 pb-5 text-sm text-muted-foreground">
              Nothing unusual, or not enough history to judge.
            </p>
          )}
          <details className="border-t px-5 py-3 text-[13px]">
            <summary className="font-medium">How well does it catch problems?</summary>
            <p className="mt-2 max-w-[75ch] text-muted-foreground">
              Nobody marked which past months were truly wrong, so changes of a known size were
              planted in a copy of the records to see how many are found.
            </p>
            {data.scores.length > 0 && (
              <div className="-mx-5 mt-2">
                <Table label="Detector test results">
                  <Head
                    columns={["Test", "Method", "Found", "Untouched periods flagged"]}
                    text={["Method"]}
                  />
                  <tbody className="divide-y">
                    {data.scores.map((s) => (
                      <tr key={s.test + s.name}>
                        <td className="py-2 align-top">
                          {s.test} ({s.planted} tries)
                        </td>
                        <Cell className="text-left">
                          {s.name}
                          <span className="block text-muted-foreground">{s.description}</span>
                        </Cell>
                        <Cell>{formatValue(s.caught, "percent")}</Cell>
                        <Cell>{formatValue(s.flagged_untouched, "percent")}</Cell>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            )}
            <ul className="max-w-[75ch] list-disc space-y-1 pl-4 text-muted-foreground">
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
