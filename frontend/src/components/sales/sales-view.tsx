"use client";

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";

import { Drivers } from "@/components/models/drivers";
import { ModelCard } from "@/components/models/model-card";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Figures } from "@/components/ui/figures";
import { Segmented } from "@/components/ui/segmented";
import { Bar, Cell, Head, Table } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatDay, formatSpan, formatTile, formatValue } from "@/lib/format";
import type { Churn, LeadScores, Pipeline, Segments } from "@/lib/types";

const money = (value: number) => formatValue(value, "currency");
const percent = (value: number) => formatValue(value, "percent");
const count = (value: number) => formatValue(Math.round(value), "number");

export function SalesView() {
  const customers = useSearchParams().get("view") === "customers";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div>
          <h1 className="text-xl font-semibold">Sales Intelligence</h1>
          <p className="mt-0.5 text-[13px] text-muted-foreground">
            {customers
              ? "Who buys, how they differ, and who is likely to stay away"
              : "Wholesale leads and how likely each one is to be won"}
          </p>
        </div>
        <Segmented
          label="View"
          value={customers ? "customers" : "leads"}
          onChange={(view) => window.history.replaceState(null, "", `?view=${view}`)}
          options={[
            { value: "leads", label: "Wholesale leads" },
            { value: "customers", label: "Customers" },
          ]}
        />
      </div>
      {customers ? <Customers /> : <Leads />}
    </div>
  );
}

function Leads() {
  const pipeline = useQuery({
    queryKey: ["pipeline"],
    queryFn: () => api<Pipeline>("/sales/pipeline"),
  });
  const scores = useQuery({
    queryKey: ["predictions", "leads"],
    queryFn: () => api<LeadScores>("/sales/leads"),
  });
  const p = pipeline.data;
  return (
    <>
      {p ? (
        <Figures
          items={[
            { label: "Open leads", value: count(p.open_leads), testId: "open-leads" },
            { label: "Estimated value", value: formatTile(p.open_value, "currency") },
            {
              label: "Won",
              value: count(p.won),
              note: `${count(p.lost)} lost, ${formatSpan(p.period)}`,
            },
            { label: "Win rate", value: p.win_rate === null ? "—" : percent(p.win_rate) },
          ]}
        />
      ) : (
        <Card>
          <QueryState error={pipeline.error} retry={pipeline.refetch} className="h-16" />
        </Card>
      )}
      <div className="grid items-start gap-4 xl:grid-cols-3">
        <Card className="min-w-0 xl:col-span-2">
          <CardHeader
            title="Open leads, most likely first"
            description="The chance is predicted. Everything else is from the lead's record."
          />
          {scores.data ? (
            scores.data.rows.length ? (
              <div className="max-h-[34rem] overflow-y-auto">
                <Table label="Open leads">
                  <Head
                    columns={["Company", "Chance to win", "Estimated value", "Main reasons"]}
                    text={["Main reasons"]}
                  />
                  <tbody className="divide-y">
                    {scores.data.rows.map((lead) => (
                      <tr key={lead.lead_id}>
                        <td className="py-2 align-top">
                          <span className="font-medium">{lead.company}</span>
                          <span className="block text-muted-foreground">
                            Since {formatDay(lead.created_on)}
                          </span>
                        </td>
                        <Cell className="min-w-28">
                          {percent(lead.probability)}
                          <span className="mt-1.5 block">
                            <Bar share={lead.probability} />
                          </span>
                        </Cell>
                        <Cell>{money(lead.value)}</Cell>
                        <Cell>
                          <Drivers drivers={lead.drivers} />
                        </Cell>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              </div>
            ) : (
              <p className="px-5 pb-5 text-sm text-muted-foreground">No leads are open.</p>
            )
          ) : (
            <QueryState error={scores.error} retry={scores.refetch} className="h-72" />
          )}
        </Card>
        <Card className="min-w-0">
          <CardHeader
            title="Win rate by lead source"
            description={p && `Leads closed ${formatSpan(p.period)}`}
          />
          {p ? (
            <ul className="space-y-3 px-5 pb-5 text-[13px]">
              {p.sources.map((source) => (
                <li key={source.lead_source}>
                  <div className="mb-1.5 flex justify-between gap-3">
                    <span>{source.lead_source}</span>
                    <span className="tabular-nums">
                      {percent(source.win_rate)}{" "}
                      <span className="text-muted-foreground">of {source.closed}</span>
                    </span>
                  </div>
                  <Bar share={source.win_rate} />
                </li>
              ))}
            </ul>
          ) : (
            <QueryState error={pipeline.error} retry={pipeline.refetch} className="h-40" />
          )}
        </Card>
      </div>
      <ModelCard kind="leads" title="Lead conversion model" />
    </>
  );
}

function Customers() {
  const churn = useQuery({
    queryKey: ["predictions", "churn"],
    queryFn: () => api<Churn>("/customers/churn"),
  });
  const segments = useQuery({
    queryKey: ["predictions", "segments"],
    queryFn: () => api<Segments>("/customers/segments"),
  });
  const c = churn.data;
  return (
    <>
      {c && (
        <Figures
          items={[
            { label: "Recent customers", value: count(c.customers), note: "Bought in 180 days" },
            {
              label: "Likely not to return",
              value: count(c.expected_lost),
              note: `Predicted, next ${c.outcome_days} days`,
            },
            {
              label: "Spend at risk",
              value: formatTile(c.spend_at_risk, "currency"),
              note: "Predicted, same period",
            },
            {
              label: "Late delivery starts at",
              value: `${c.late_after + 1} days`,
              note: "Found by the model",
            },
          ]}
        />
      )}
      <Card className="min-w-0">
        <CardHeader
          title="Customers worth winning back first"
          description="Ranked by spend at risk: the predicted chance of no order times what they usually spend in 90 days"
        />
        {c ? (
          <div className="max-h-[34rem] overflow-y-auto">
            <Table label="Customers at risk">
              <Head
                columns={[
                  "Customer",
                  "Chance of no order",
                  "Spend at risk",
                  "Spent in 180 days",
                  "Main reasons",
                ]}
                text={["Main reasons"]}
              />
              <tbody className="divide-y">
                {c.rows.map((row) => (
                  <tr key={row.customer_id}>
                    <td className="py-2 align-top">
                      <span className="font-medium">{row.name}</span>
                      <span className="block text-muted-foreground">No. {row.customer_id}</span>
                    </td>
                    <Cell className="min-w-28">
                      {percent(row.probability)}
                      <span className="mt-1.5 block">
                        <Bar share={row.probability} />
                      </span>
                    </Cell>
                    <Cell>{money(row.spend_at_risk)}</Cell>
                    <Cell>{money(row.spend)}</Cell>
                    <Cell>
                      <Drivers drivers={row.drivers} />
                    </Cell>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
        ) : (
          <QueryState error={churn.error} retry={churn.refetch} className="h-72" />
        )}
      </Card>
      <ModelCard kind="churn" title="Customer churn model" />
      <Card className="min-w-0">
        <CardHeader
          title="Customer groups"
          description="Found by clustering on how recently, how often and how much people bought"
        />
        {segments.data ? (
          <Table label="Customer groups">
            <Head
              columns={[
                "Group",
                "Customers",
                "Share of spend",
                "Days since last order",
                "Orders",
                "Spend each",
              ]}
            />
            <tbody className="divide-y">
              {segments.data.rows.map((row) => (
                <tr key={row.name}>
                  <td className="py-2 font-medium">{row.name}</td>
                  <Cell>{count(row.customers)}</Cell>
                  <Cell className="min-w-32">
                    {percent(row.spend_share)}
                    <span className="mt-1.5 block">
                      <Bar share={row.spend_share} />
                    </span>
                  </Cell>
                  <Cell>{count(row.typical_recency)}</Cell>
                  <Cell>{count(row.typical_orders)}</Cell>
                  <Cell>{money(row.typical_spend)}</Cell>
                </tr>
              ))}
            </tbody>
          </Table>
        ) : (
          <QueryState error={segments.error} retry={segments.refetch} className="h-32" />
        )}
        <p className="px-5 pb-4 text-[13px] text-muted-foreground">
          The last three columns show the middle customer of each group.
        </p>
      </Card>
      <ModelCard kind="segments" title="How the groups were found" />
    </>
  );
}
