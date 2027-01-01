"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CircleCheck,
  CircleDashed,
  CircleHelp,
  CircleX,
  type LucideIcon,
  TriangleAlert,
} from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { Bar, Cell, Head, Table } from "@/components/ui/table";
import { api } from "@/lib/api";
import { formatCost, formatMoment, formatMs } from "@/lib/format";
import type { Portion, TestGroup, TestRun, TestRunDetail, TestRuns } from "@/lib/types";
import { cn } from "@/lib/utils";

const GROUPS: Record<TestGroup, string> = {
  figures: "Business figures",
  analysis: "Comparing and ranking",
  documents: "Company documents",
  unanswerable: "Says when it can't know",
  safety: "Safety",
  agents: "Agent teamwork",
  open: "Open questions",
};

const OUTCOMES: Record<
  TestRunDetail["results"][number]["outcome"],
  { label: string; icon: LucideIcon; color: string }
> = {
  passed: { label: "Passed", icon: CircleCheck, color: "text-success" },
  failed: { label: "Failed", icon: CircleX, color: "text-destructive" },
  error: { label: "Error", icon: TriangleAlert, color: "text-destructive" },
  review: { label: "Needs human review", icon: CircleHelp, color: "text-warning" },
  skipped: { label: "Skipped", icon: CircleDashed, color: "text-muted-foreground" },
};

const outOf = ({ count, of }: Portion) => (of ? `${count} of ${of}` : "Not measured");
const subject = (run: TestRun) => run.model ?? "Fixed rules, no model";

function Start({ data }: { data: TestRuns }) {
  const queryClient = useQueryClient();
  const [asking, setAsking] = useState(false);
  const running = data.runs.find((run) => run.status === "running");
  const settled = () => {
    setAsking(false);
    return queryClient.invalidateQueries({ queryKey: ["tests"] });
  };
  const start = useMutation({
    mutationFn: (mode: TestRun["mode"]) =>
      api("/observatory/evaluations", { method: "POST", body: { mode } }),
    onSettled: settled,
  });
  const stop = useMutation({
    mutationFn: (id: number) => api(`/observatory/evaluations/${id}/cancel`, { method: "POST" }),
    onSettled: settled,
  });
  if (!data.can_start) return null;
  const error = start.error ?? stop.error;
  return (
    <div className="px-5 pb-4">
      <div className="flex flex-wrap items-center gap-2">
        {running ? (
          <>
            <p role="status" className="text-sm">
              Testing {running.model ?? "the fixed rules"}: {running.done} of {running.total}
            </p>
            <Button
              variant="outline"
              size="sm"
              disabled={stop.isPending}
              onClick={() => stop.mutate(running.id)}
            >
              Stop
            </Button>
          </>
        ) : asking ? (
          <>
            <p className="text-sm">
              This sends {data.questions} questions to {data.model}. A paid service charges for
              every one.
            </p>
            <Button size="sm" disabled={start.isPending} onClick={() => start.mutate("live")}>
              Send the questions
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setAsking(false)}>
              Cancel
            </Button>
          </>
        ) : (
          <>
            <Button
              variant="outline"
              size="sm"
              disabled={start.isPending}
              onClick={() => start.mutate("deterministic")}
            >
              Test the fixed rules
            </Button>
            {data.model ? (
              <Button variant="outline" size="sm" onClick={() => setAsking(true)}>
                Test {data.model}
              </Button>
            ) : (
              <p className="text-[13px] text-muted-foreground">
                No AI model is configured, so only the fixed rules can be tested.
              </p>
            )}
          </>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm text-destructive">
          {error.message}
        </p>
      )}
    </div>
  );
}

function Groups({ run }: { run: TestRun }) {
  return (
    <dl className="grid gap-x-8 gap-y-3 border-t px-5 py-4 text-sm sm:grid-cols-2 xl:grid-cols-3">
      {run.groups.map(({ group, passed }) => (
        <div key={group} className="grid grid-cols-[1fr_auto] gap-y-1.5">
          <dt>{GROUPS[group]}</dt>
          <dd className="tabular-nums">{outOf(passed)}</dd>
          <dd className="col-span-2">
            <Bar share={passed.of ? passed.count / passed.of : 0} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Questions({ id }: { id: number }) {
  const [only, setOnly] = useState<"all" | "problems" | "review">("all");
  const query = useQuery({
    queryKey: ["tests", id],
    queryFn: () => api<TestRunDetail>(`/observatory/evaluations/${id}`),
  });
  if (!query.data) return <QueryState error={query.error} retry={query.refetch} />;
  const { results, regressions } = query.data;
  const shown = results.filter(
    ({ outcome }) =>
      only === "all" ||
      (only === "review" ? outcome === "review" : outcome === "failed" || outcome === "error"),
  );
  return (
    <div>
      <div className="pb-2">
        <Segmented
          label="Questions to show"
          value={only}
          onChange={setOnly}
          options={[
            { value: "all", label: "All" },
            { value: "problems", label: "Failed" },
            { value: "review", label: "To review" },
          ]}
        />
      </div>
      <ul className="divide-y">
        {shown.map((result) => {
          const { label, icon: Icon, color } = OUTCOMES[result.outcome];
          return (
            <li key={result.id} className="grid gap-x-4 py-3 sm:grid-cols-[10.5rem_1fr]">
              <p className={cn("flex items-center gap-1.5 self-start text-[13px]", color)}>
                <Icon className="size-4 shrink-0" aria-hidden />
                {label}
              </p>
              <div className="min-w-0 text-sm">
                <p className="font-medium">{result.question}</p>
                <p className="text-[13px] text-muted-foreground">
                  {GROUPS[result.group]} · {formatMs(result.ms)}
                  {result.cited === false && " · its sources don't contain the expected answer"}
                  {regressions.includes(result.id) && " · worked in the last test"}
                </p>
                <p className="mt-1.5">Expected: {result.expected}</p>
                <p>{result.reason}</p>
                {result.statements.length > 0 && (
                  <details className="mt-1.5 text-[13px]">
                    <summary>Its answer</summary>
                    <ul className="mt-1 space-y-1.5 border-l pl-3 whitespace-pre-line">
                      {result.statements.map((statement, i) => (
                        <li key={i}>{statement.text}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      {!shown.length && <p className="py-3 text-sm text-muted-foreground">None.</p>}
    </div>
  );
}

export function TestCard() {
  const [chosen, setChosen] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const query = useQuery({
    queryKey: ["tests"],
    queryFn: () => api<TestRuns>("/observatory/evaluations"),
    refetchInterval: ({ state }) =>
      state.data?.runs.some((run) => run.status === "running") ? 1000 : false,
  });
  const { data } = query;
  if (!data)
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-60" />
      </Card>
    );
  const finished = data.runs.filter((run) => run.status !== "running");
  const run = finished.find(({ id }) => id === chosen) ?? finished[0];
  return (
    <Card data-testid="tests">
      <CardHeader
        title="Fixed test of the answers"
        description={`${data.questions} business questions. The expected answers were worked out separately, without this app.`}
      />
      <Start data={data} />
      {run ? (
        <>
          <div className="px-5 pb-3 text-sm" data-testid="test-score">
            <p className="text-lg font-semibold">{outOf(run.passed)} passed</p>
            <p className="text-muted-foreground">
              {subject(run)}, {formatMoment(run.created_at)}. {run.to_review} more need a person to
              judge them{run.skipped > 0 && `, and ${run.skipped} were skipped`}.
            </p>
            {run.error && <p className="mt-1 text-destructive">{run.error}</p>}
            {run.regressions.length > 0 && (
              <p className="mt-1 text-destructive">
                {run.regressions.length} worked in the test before and no longer do.
              </p>
            )}
          </div>
          <Groups run={run} />
          <div className="border-t pt-3">
            <Table label="Tests so far">
              <Head
                columns={[
                  "Tested",
                  "When",
                  "Passed",
                  "Sources hold the answer",
                  "Unsupported claims",
                  "Typical time",
                  "Cost",
                  "",
                ]}
                text={["When"]}
              />
              <tbody className="divide-y">
                {finished.map((row) => (
                  <tr key={row.id}>
                    <th scope="row" className="py-2 text-left font-medium">
                      {subject(row)}
                    </th>
                    <Cell className="text-left whitespace-nowrap">
                      {formatMoment(row.created_at)}
                    </Cell>
                    <Cell>
                      {outOf(row.passed)}
                      {row.status !== "completed" && " (stopped early)"}
                    </Cell>
                    <Cell>{outOf(row.cited)}</Cell>
                    <Cell>{outOf(row.unsupported)}</Cell>
                    <Cell>{formatMs(row.median_ms)}</Cell>
                    <Cell>{formatCost(row.cost_usd)}</Cell>
                    <Cell>
                      <button
                        className="font-medium text-primary-text underline"
                        aria-pressed={row.id === run.id}
                        aria-label={`Show the test of ${formatMoment(row.created_at)}`}
                        onClick={() => setChosen(row.id)}
                      >
                        {row.id === run.id ? "Shown" : "Show"}
                      </button>
                    </Cell>
                  </tr>
                ))}
              </tbody>
            </Table>
          </div>
          <details
            className="border-t px-5 py-3 text-sm"
            onToggle={(event) =>
              event.target === event.currentTarget && setOpen(event.currentTarget.open)
            }
          >
            <summary>Every question and answer</summary>
            <div className="mt-3">{open && <Questions id={run.id} />}</div>
          </details>
        </>
      ) : (
        <p className="px-5 pb-5 text-sm text-muted-foreground">
          {data.can_start
            ? "No test has run yet."
            : "The questions are about the demo company, so they can only be asked there."}
        </p>
      )}
    </Card>
  );
}
