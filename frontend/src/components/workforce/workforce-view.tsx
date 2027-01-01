"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { OctagonX, Play } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { AgentSheet } from "@/components/workforce/agent-sheet";
import { Network } from "@/components/workforce/network";
import { RunList, RunReport } from "@/components/workforce/run-report";
import { api, useMe, useRun, useWorkforce } from "@/lib/api";
import { formatCost } from "@/lib/format";
import type { Agent, Run, RunDetail, Workforce } from "@/lib/types";
import { cn } from "@/lib/utils";

const EXAMPLES = [
  "Give me an overview of the business",
  "Which campaigns waste ad spend, and what do customers complain about?",
  "How was profit last quarter, and what is the outlook?",
];

function EmergencyStop({ paused }: { paused: boolean }) {
  const queryClient = useQueryClient();
  const change = useMutation({
    mutationFn: () => api("/agents/pause", { method: "POST", body: { paused: !paused } }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["agents"] }),
  });
  return (
    <div className="shrink-0 text-right">
      <Button
        variant="outline"
        disabled={change.isPending}
        onClick={() => change.mutate()}
        className={cn(!paused && "text-destructive")}
      >
        {paused ? <Play /> : <OctagonX />}
        {paused ? "Let automation run again" : "Stop all automation"}
      </Button>
      <p role="alert" className="mt-1 text-[13px] text-destructive empty:hidden">
        {change.error?.message}
      </p>
    </div>
  );
}

function RunForm({ paused, onStarted }: { paused: boolean; onStarted: (run: Run) => void }) {
  const [objective, setObjective] = useState("");
  const start = useMutation({
    mutationFn: (text: string) =>
      api<Run>("/runs", { method: "POST", body: { objective: text, kind: "team" } }),
    onSuccess: (run) => {
      setObjective("");
      onStarted(run);
    },
  });
  return (
    <Card className="p-5">
      <form
        className="flex flex-col items-stretch gap-3 sm:flex-row sm:items-end"
        onSubmit={(event) => {
          event.preventDefault();
          start.mutate(objective);
        }}
      >
        <label className="block flex-1 text-[13px] font-medium">
          Objective
          <Textarea
            value={objective}
            onChange={(event) => setObjective(event.target.value)}
            required
            minLength={3}
            maxLength={1000}
            rows={2}
            placeholder="What should the agents find out?"
            className="mt-1.5 min-h-16 font-normal"
          />
        </label>
        <Button type="submit" disabled={paused || start.isPending}>
          <Play /> Run agents
        </Button>
      </form>
      <div className="mt-3 flex flex-wrap gap-2">
        {EXAMPLES.map((example) => (
          <button
            key={example}
            onClick={() => setObjective(example)}
            className="rounded-md bg-muted px-2.5 py-1 text-left text-[13px] text-muted-foreground hover:text-foreground"
          >
            {example}
          </button>
        ))}
      </div>
      <p role="alert" className="mt-3 text-sm text-destructive empty:hidden">
        {start.error?.message}
      </p>
    </Card>
  );
}

/** The network and the same events as text. A finished run can be stepped through again. */
function Activity({ agents, detail }: { agents: Agent[]; detail: RunDetail | undefined }) {
  const [step, setStep] = useState<number | null>(null);
  const events = detail?.events ?? [];
  const ended = Boolean(detail?.run.finished_at);
  const shown = ended && step !== null ? events.slice(0, step) : events;
  const complete = shown.length === events.length;
  const title = (key: string) => agents.find((a) => a.key === key)?.title ?? key;
  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
      <Card className="flex min-w-0 flex-col">
        <CardHeader
          title="Agent network"
          description={
            detail
              ? "Drawn from the events this run recorded."
              : "Start a run to see which agents work and what they pass on."
          }
        />
        <div className="flex-1 overflow-x-auto border-t">
          <Network agents={agents} events={shown} ended={!detail || (ended && complete)} />
        </div>
        {ended && events.length > 1 && (
          <label className="flex items-center gap-4 border-t px-5 py-3 text-[13px]">
            <span className="shrink-0">Step through</span>
            <input
              type="range"
              min={1}
              max={events.length}
              value={shown.length}
              onChange={(event) => setStep(Number(event.target.value))}
              className="w-full accent-primary-solid"
            />
            <span className="shrink-0 text-muted-foreground tabular-nums">
              {shown.length} of {events.length}
            </span>
          </label>
        )}
      </Card>
      <Card className="flex min-w-0 flex-col">
        <CardHeader title="Activity" />
        <ol
          tabIndex={0}
          aria-label="Activity"
          className="h-80 divide-y overflow-y-auto border-t text-[13px] xl:h-auto xl:flex-[1_1_0px]"
          data-testid="events"
        >
          {shown.length === 0 && (
            <li className="px-5 py-4 text-muted-foreground">Nothing recorded yet.</li>
          )}
          {shown.map((event) => (
            <li key={event.id} className="px-5 py-2">
              <p className="flex justify-between gap-3">
                <span className="font-medium">
                  {title(event.agent)}
                  {event.target && ` → ${title(event.target)}`}
                </span>
                <span
                  className={cn(
                    "shrink-0 text-xs text-muted-foreground",
                    event.kind === "failed" && "text-destructive",
                    (event.kind === "blocked" || event.kind === "retried") && "text-warning",
                  )}
                >
                  {event.kind}
                </span>
              </p>
              <p
                className={cn(
                  "line-clamp-2 break-words text-muted-foreground",
                  event.kind === "tool" && "font-mono text-xs leading-5",
                )}
              >
                {event.text}
              </p>
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}

function AgentTable({
  workforce,
  onOpen,
}: {
  workforce: Workforce;
  onOpen: (key: string) => void;
}) {
  return (
    <Card>
      <CardHeader
        title="Agents"
        description="Counted from the stored history of runs you can see. Verified means the figures were found in the cited sources."
      />
      <div className="overflow-x-auto border-t">
        <table className="w-full min-w-[52rem] text-[13px]" data-testid="agents">
          <thead className="text-left text-muted-foreground">
            <tr className="border-b [&_th]:px-3 [&_th]:py-2.5 [&_th]:font-medium [&_th:first-child]:pl-5 [&_th:last-child]:pr-5">
              <th>Agent</th>
              <th>Status</th>
              <th className="text-right">Finished</th>
              <th className="text-right">Failed</th>
              <th className="text-right">Verified</th>
              <th className="text-right">Average time</th>
              <th className="text-right">Tokens</th>
              <th className="text-right">Cost</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {workforce.agents.map(({ key, title, role, settings, working, stats }) => (
              <tr
                key={key}
                className="align-top [&_td]:px-3 [&_td]:py-3 [&_td:first-child]:pl-5 [&_td:last-child]:pr-5"
              >
                <td className="max-w-md">
                  <button
                    onClick={() => onOpen(key)}
                    className="text-sm font-medium text-primary-text hover:underline"
                  >
                    {title}
                  </button>
                  <p className="mt-0.5 text-muted-foreground">{role}</p>
                </td>
                <td className="whitespace-nowrap">
                  {!settings.enabled ? (
                    <span className="text-muted-foreground">Off</span>
                  ) : workforce.paused ? (
                    <span className="text-warning">Stopped</span>
                  ) : working ? (
                    <span className="text-primary-text">Working</span>
                  ) : (
                    "Ready"
                  )}
                </td>
                <td className="text-right tabular-nums">{stats.completed}</td>
                <td className="text-right tabular-nums">{stats.failed}</td>
                <td className="text-right whitespace-nowrap tabular-nums">
                  {stats.checked_statements
                    ? `${stats.verified_statements} of ${stats.checked_statements}`
                    : "–"}
                </td>
                <td className="text-right whitespace-nowrap tabular-nums">
                  {stats.average_seconds === null ? "–" : `${stats.average_seconds.toFixed(2)} s`}
                </td>
                <td className="text-right tabular-nums">{stats.tokens.toLocaleString("en-US")}</td>
                <td className="text-right tabular-nums">{formatCost(stats.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export function WorkforceView() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const chosen = Number(useSearchParams().get("run")) || null;
  const [openAgent, setOpenAgent] = useState<string | null>(null);
  const { data: me } = useMe();
  const workforce = useWorkforce();
  const runs = useQuery({
    queryKey: ["runs", "team"],
    queryFn: () => api<Run[]>("/runs?kind=team"),
  });
  const selected = chosen ?? runs.data?.[0]?.id ?? null;
  const run = useRun(selected);
  const finished = run.data?.run.finished_at;

  // The run's results change the lists and counts around it.
  useEffect(() => {
    if (!finished) return;
    for (const key of ["runs", "agents", "approvals"]) {
      void queryClient.invalidateQueries({ queryKey: [key] });
    }
  }, [finished, queryClient]);

  if (!workforce.data) {
    return (
      <Card>
        <QueryState error={workforce.error} retry={workforce.refetch} className="h-96" />
      </Card>
    );
  }
  const { paused, mode, model, agents } = workforce.data;
  const select = (id: number) => router.replace(`/workforce?run=${id}`, { scroll: false });
  const isAdmin = me?.role === "admin" || me?.role === "owner";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">AI Workforce</h1>
          <p className="mt-1 max-w-2xl text-[13px] text-muted-foreground" data-testid="mode">
            <span className="font-medium text-foreground">
              {mode === "live" ? `Live AI: ${model}. ` : "No AI in use. "}
            </span>
            {mode === "live"
              ? "Agents plan, look things up and write with a model, inside limits enforced in code."
              : "Agents follow fixed steps: real lookups on your records, routed by keywords and worded by templates."}
          </p>
        </div>
        {isAdmin && <EmergencyStop paused={paused} />}
      </div>
      {paused && (
        <p role="status" className="rounded-xl border border-warning/40 px-5 py-3 text-sm">
          Automation is stopped. No agent or workflow runs, and no action can be approved until an administrator
          turns them back on.
        </p>
      )}
      <RunForm
        paused={paused}
        onStarted={(started) => {
          void queryClient.invalidateQueries({ queryKey: ["runs"] });
          select(started.id);
        }}
      />
      {run.error && (
        <Card>
          <QueryState error={run.error} retry={run.refetch} />
        </Card>
      )}
      <Activity key={selected} agents={agents} detail={run.data} />
      {run.data && runs.data && (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
          <RunReport detail={run.data} />
          <Card>
            <CardHeader title="Run history" />
            <RunList runs={runs.data} current={selected} onSelect={select} />
          </Card>
        </div>
      )}
      <AgentTable workforce={workforce.data} onOpen={setOpenAgent} />
      <AgentSheet
        agent={agents.find((a) => a.key === openAgent)}
        canEdit={isAdmin}
        onClose={() => setOpenAgent(null)}
      />
    </div>
  );
}
