"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { EvaluationCard } from "@/components/knowledge/evaluation-card";
import { ActivityCard } from "@/components/observatory/activity-card";
import { TestCard } from "@/components/observatory/test-card";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Figures } from "@/components/ui/figures";
import { Segmented } from "@/components/ui/segmented";
import { Cell, Head, Table } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatCost, formatMoment, formatMs, formatPortion } from "@/lib/format";
import type { Observatory, WorkKind } from "@/lib/types";

const KINDS: Record<WorkKind, string> = {
  assistant: "Assistant answers",
  agents: "Agent tasks",
  workflows: "Workflow steps",
};

const total = (rows: { completed: number; failed: number }[]) => ({
  count: rows.reduce((sum, r) => sum + r.completed, 0),
  of: rows.reduce((sum, r) => sum + r.completed + r.failed, 0),
});

function Headline({ data }: { data: Observatory }) {
  const { models, approvals } = data;
  const done = total(data.work);
  const claims = models.reduce(
    (sum, m) => ({ count: sum.count + m.unsupported.count, of: sum.of + m.unsupported.of }),
    { count: 0, of: 0 },
  );
  const unpriced = models.reduce((sum, m) => sum + m.unpriced, 0);
  const live = models.filter((m) => m.model).reduce((sum, m) => sum + m.calls, 0);
  const decided = approvals.approved + approvals.rejected;
  return (
    <Figures
      items={[
        {
          label: "Work that succeeded",
          value: formatPortion(done),
          note: `${done.count} of ${done.of} answers, tasks and steps`,
          testId: "succeeded",
        },
        {
          label: "AI cost",
          value: formatCost(models.reduce((sum, m) => sum + m.cost_usd, 0)),
          note: unpriced
            ? `Without ${unpriced} uses of unknown price`
            : live
              ? `${live} uses of a model`
              : "No AI model was used",
        },
        {
          label: "Unsupported claims",
          value: formatPortion(claims),
          note: `${claims.count} of ${claims.of} claims not found in their sources`,
        },
        {
          label: "Approved by people",
          value: formatPortion({ count: approvals.approved, of: decided }),
          note: `${approvals.approved} of ${decided} decisions`,
        },
      ]}
    />
  );
}

function WorkCard({ data }: { data: Observatory }) {
  return (
    <Card>
      <CardHeader title="Speed and reliability" description="By the part of NEXUS that did it" />
      {data.work.length ? (
        <Table label="Speed and reliability">
          <Head columns={["Work", "Succeeded", "Failed", "Typical time", "Slowest 5%"]} />
          <tbody className="divide-y">
            {data.work.map((row) => (
              <tr key={row.kind}>
                <th scope="row" className="py-2 text-left font-medium">
                  {KINDS[row.kind]}
                </th>
                <Cell>{row.completed}</Cell>
                <Cell>{row.failed}</Cell>
                <Cell>{formatMs(row.median_ms)}</Cell>
                <Cell>over {formatMs(row.slow_ms)}</Cell>
              </tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <Empty>Nothing has run in this period.</Empty>
      )}
    </Card>
  );
}

function ModelsCard({ data }: { data: Observatory }) {
  return (
    <Card>
      <CardHeader
        title="Models in use"
        description="Work done by fixed rules is listed apart, because no AI wrote it"
      />
      {data.models.length ? (
        <Table label="Models in use">
          <Head
            columns={[
              "Model",
              "Uses",
              "Failed",
              "Typical time",
              "Tokens",
              "Cost",
              "Unsupported claims",
            ]}
          />
          <tbody className="divide-y">
            {data.models.map((row) => (
              <tr key={row.model}>
                <th scope="row" className="py-2 text-left font-medium">
                  {row.model ?? "Fixed rules, no model"}
                </th>
                <Cell>{row.calls}</Cell>
                <Cell>{row.failed}</Cell>
                <Cell>{formatMs(row.median_ms)}</Cell>
                <Cell>{row.tokens.toLocaleString("en-US")}</Cell>
                <Cell>
                  {row.unpriced && row.unpriced === row.calls
                    ? "Unknown"
                    : formatCost(row.cost_usd)}
                </Cell>
                <Cell>
                  {row.unsupported.of
                    ? `${row.unsupported.count} of ${row.unsupported.of}`
                    : "No claims"}
                </Cell>
              </tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <Empty>Nothing has run in this period.</Empty>
      )}
    </Card>
  );
}

function FailuresCard({ failures }: { failures: Observatory["failures"] }) {
  return (
    <Card>
      <CardHeader title="Recent failures" description="The same error is listed once" />
      {failures === null ? (
        <Empty>Errors can name customers and accounts, so the demo doesn&apos;t show them.</Empty>
      ) : failures.length ? (
        <ul className="divide-y border-t">
          {failures.map((failure) => (
            <li key={failure.kind + failure.error} className="px-5 py-3 text-sm">
              <p className="break-words">{failure.error}</p>
              <p className="mt-0.5 text-[13px] text-muted-foreground">
                {KINDS[failure.kind]} · {failure.count}{" "}
                {failure.count === 1 ? "time" : "times, last"} {formatMoment(failure.latest)}
              </p>
            </li>
          ))}
        </ul>
      ) : (
        <Empty>Nothing failed in this period.</Empty>
      )}
    </Card>
  );
}

function PeopleCard({ approvals }: { approvals: Observatory["approvals"] }) {
  const { median_minutes: minutes } = approvals;
  const rows = [
    ["Approved", approvals.approved],
    ["Rejected", approvals.rejected],
    ["Ran out without a decision", approvals.expired],
    ["Waiting now", approvals.pending],
    [
      "Typical wait for a decision",
      minutes === null
        ? "No decisions yet"
        : minutes < 1
          ? "Under a minute"
          : minutes < 90
            ? `${minutes.toFixed(0)} min`
            : `${(minutes / 60).toFixed(1)} hours`,
    ],
  ];
  return (
    <Card>
      <CardHeader title="Human approvals" description="Requests made in this period" />
      <dl className="divide-y border-t text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="flex justify-between gap-4 px-5 py-2.5">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

function WorkflowsCard({ rows }: { rows: Observatory["workflows"] }) {
  return (
    <Card>
      <CardHeader
        title="Workflow performance"
        description="Working time, without waiting for approvals"
      />
      {rows.length ? (
        <Table label="Workflow performance">
          <Head columns={["Workflow", "Runs", "Completed", "Failed", "Typical time"]} />
          <tbody className="divide-y">
            {rows.map((row) => (
              <tr key={row.name}>
                <th scope="row" className="py-2 text-left font-medium">
                  {row.name}
                </th>
                <Cell>{row.runs}</Cell>
                <Cell>{row.completed}</Cell>
                <Cell>{row.failed}</Cell>
                <Cell>{formatMs(row.median_ms)}</Cell>
              </tr>
            ))}
          </tbody>
        </Table>
      ) : (
        <Empty>No workflow has run in this period.</Empty>
      )}
    </Card>
  );
}

const MEASURES: [string, string, string][] = [
  [
    "Unsupported claims",
    "Checked on every answer",
    "Code looks for each figure in the sources the claim cites. It can't tell if the words around the figure twist its meaning.",
  ],
  [
    "Citation correctness",
    "Checked by the fixed test",
    "For questions with a known answer, a cited source has to contain that answer.",
  ],
  [
    "Retrieval relevance",
    "Checked by the search test",
    "Real searches have no known right answer, so they are not scored.",
  ],
  [
    "Advice and explanations",
    "Needs a person",
    "There is no right answer to compare with, so no percentage is shown.",
  ],
];

function MeasuresCard() {
  return (
    <Card>
      <CardHeader title="What is measured, and what is not" />
      <dl className="divide-y border-t text-sm">
        {MEASURES.map(([name, how, limit]) => (
          <div key={name} className="grid gap-x-4 px-5 py-3 sm:grid-cols-[11rem_1fr]">
            <dt className="font-medium">{name}</dt>
            <dd>
              {how}
              <p className="text-[13px] text-muted-foreground">{limit}</p>
            </dd>
          </div>
        ))}
      </dl>
    </Card>
  );
}

const Empty = ({ children }: { children: React.ReactNode }) => (
  <p className="px-5 pb-5 text-sm text-muted-foreground">{children}</p>
);

export function ObservatoryView() {
  const [days, setDays] = useState("30");
  const query = useQuery({
    queryKey: ["observatory", days],
    queryFn: () => api<Observatory>(`/observatory?days=${days}`),
    placeholderData: (previous) => previous,
  });
  const { data } = query;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="max-w-2xl">
          <h1 className="text-xl font-semibold">AI Observatory</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            How well the AI in this workspace works, counted from what every answer, task and step
            stored about itself. Tests are kept out of these figures.
          </p>
        </div>
        <Segmented
          label="Period"
          value={days}
          onChange={setDays}
          options={["7", "30", "90"].map((value) => ({ value, label: `${value} days` }))}
        />
      </div>
      {data ? (
        <>
          <Headline data={data} />
          <div className="grid items-start gap-4 *:min-w-0 xl:grid-cols-2">
            <ActivityCard daily={data.daily} />
            <div className="space-y-4">
              <WorkCard data={data} />
              <FailuresCard failures={data.failures} />
            </div>
          </div>
        </>
      ) : (
        <Card>
          <QueryState error={query.error} retry={query.refetch} className="h-80" />
        </Card>
      )}
      <TestCard />
      {data && (
        <>
          <ModelsCard data={data} />
          <div className="grid items-start gap-4 *:min-w-0 xl:grid-cols-2">
            <div className="space-y-4">
              <WorkflowsCard rows={data.workflows} />
              <PeopleCard approvals={data.approvals} />
            </div>
            <MeasuresCard />
          </div>
        </>
      )}
      <EvaluationCard />
    </div>
  );
}
