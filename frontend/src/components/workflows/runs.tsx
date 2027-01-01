"use client";

import { ReactFlowProvider } from "@xyflow/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RotateCcw, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Canvas, toEdge, toNode } from "@/components/workflows/canvas";
import { KINDS, STATES } from "@/components/workflows/steps";
import { api, useCatalog, useWorkflowRun } from "@/lib/api";
import { formatCost, formatMoment } from "@/lib/format";
import type { Row, StepRun, WorkflowRun, WorkflowRunDetail } from "@/lib/types";
import { cn } from "@/lib/utils";

const TRIGGER: Record<string, string> = {
  manual: "by hand",
  schedule: "on schedule",
  webhook: "by a webhook",
  import: "by an import",
};
const SHOWN = 20;
const show = (value: Row[string]) =>
  value === null || value === undefined
    ? ""
    : typeof value === "number"
      ? value.toLocaleString("en-US", { maximumFractionDigits: 4 })
      : typeof value === "boolean"
        ? value
          ? "yes"
          : "no"
        : value;

export function RowTable({
  rows,
  label,
  all = false,
}: {
  rows: Row[];
  label: string;
  /** Show every row, where people decide about them. */
  all?: boolean;
}) {
  const shown = all ? rows : rows.slice(0, SHOWN);
  const names = [...new Set(shown.flatMap((row) => Object.keys(row)))];
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={label}>
      <table className="w-full text-left text-[13px]">
        <thead>
          <tr className="border-b text-muted-foreground">
            {names.map((name) => (
              <th key={name} className="px-3 py-1.5 font-medium whitespace-nowrap">
                {name.replaceAll("_", " ")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {shown.map((row, i) => (
            <tr key={i} className="border-b last:border-0">
              {names.map((name) => (
                <td
                  key={name}
                  title={String(row[name] ?? "")}
                  className="max-w-64 truncate px-3 py-1.5"
                >
                  {show(row[name])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > shown.length && (
        <p className="px-3 py-2 text-[13px] text-muted-foreground">
          The first {SHOWN} of {rows.length} rows.
        </p>
      )}
    </div>
  );
}

const DELIVERY: Record<string, string> = {
  done: "text-success",
  "not sent": "text-destructive",
  unclear: "text-warning",
};

function StepResult({ step, label }: { step: StepRun; label: string }) {
  const { rows = [], text, note, deliveries, agent_run_id, approval_id } = step.output;
  return (
    <Card data-testid="step-result">
      <CardHeader
        title={label}
        description={
          <>
            <span className={STATES[step.status].text}>{STATES[step.status].label}</span>
            {step.attempts > 1 && `, after ${step.attempts} tries`}
            {note && `. ${note}`}
          </>
        }
      />
      {step.error && <p className="px-5 pb-4 text-sm text-destructive">{step.error}</p>}
      {(agent_run_id || approval_id) && (
        <p className="px-5 pb-4 text-sm">
          <Link
            href={agent_run_id ? `/workforce?run=${agent_run_id}` : "/approvals"}
            className="text-primary-text underline"
          >
            {agent_run_id ? "See what each agent did" : "Open the Approval Center"}
          </Link>
        </p>
      )}
      {deliveries && (
        <ul className="space-y-1 border-t px-5 py-4 text-sm">
          {deliveries.map((d, i) => (
            <li key={i}>
              <span className={cn("font-medium", DELIVERY[d.status])}>{d.status}</span>
              {d.to && ` · ${d.to}`}
              {d.result && <span className="text-muted-foreground"> · {d.result}</span>}
            </li>
          ))}
        </ul>
      )}
      {text && <p className="border-t px-5 py-4 text-sm break-words whitespace-pre-line">{text}</p>}
      {rows.length > 0 && (
        <div className="border-t px-2 py-2">
          <RowTable rows={rows} label={`Rows from ${label}`} />
        </div>
      )}
      {step.model && (
        <p className="border-t px-5 py-3 text-[13px] text-muted-foreground">
          {step.model}: {(step.input_tokens + step.output_tokens).toLocaleString("en-US")} tokens,{" "}
          {formatCost(step.cost_usd)}
        </p>
      )}
    </Card>
  );
}

function RunView({ detail }: { detail: WorkflowRunDetail }) {
  const { run, graph, steps } = detail;
  const queryClient = useQueryClient();
  const { data: catalog } = useCatalog();
  const [chosen, setChosen] = useState<string | null>(null);
  const change = useMutation({
    mutationFn: (what: "cancel" | "retry") =>
      api(`/workflow-runs/${run.id}/${what}`, { method: "POST" }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["workflow-run", run.id] }),
  });
  const byNode = Object.fromEntries(steps.map((s) => [s.node, s]));
  // What went wrong or waits is what people come to see; otherwise the last step that did work.
  const current =
    chosen ??
    (
      steps.findLast((s) => s.status === "failed" || s.status === "waiting") ??
      steps.findLast((s) => s.status !== "skipped")
    )?.node;
  const nodes = useMemo(() => graph.nodes.map(toNode), [graph]);
  const edges = useMemo(() => graph.edges.map(toEdge), [graph]);
  const name = (id: string) => graph.nodes.find((n) => n.id === id)?.label ?? id;
  return (
    <div className="min-w-0 space-y-4">
      <Card className="overflow-hidden">
        <CardHeader
          title={`Run ${run.id}`}
          description={
            <>
              <span data-testid="run-status" className={STATES[run.status].text}>
                {STATES[run.status].label}
              </span>
              . Started {TRIGGER[run.trigger]}, for {run.requested_by},{" "}
              {formatMoment(run.created_at)}. Version {run.version}.{" "}
              {run.mode === "live" ? "AI steps used a model." : "No AI model was used."}
            </>
          }
        >
          {!run.finished_at ? (
            <Button
              variant="outline"
              size="sm"
              disabled={run.cancel_requested || change.isPending}
              onClick={() => change.mutate("cancel")}
            >
              <X /> {run.cancel_requested ? "Stopping" : "Cancel"}
            </Button>
          ) : (
            (run.status === "failed" || run.status === "cancelled") && (
              <Button
                variant="outline"
                size="sm"
                disabled={change.isPending}
                onClick={() => change.mutate("retry")}
              >
                <RotateCcw /> Continue from here
              </Button>
            )
          )}
        </CardHeader>
        {(change.error || run.error) && (
          <p role="alert" className="px-5 pb-4 text-sm break-words text-destructive">
            {change.error?.message ?? run.error}
          </p>
        )}
        <div className="border-t">
          <ReactFlowProvider>
            <Canvas
              label="The path this run took. The list below holds the same steps."
              nodes={nodes}
              edges={edges}
              states={Object.fromEntries(steps.map((s) => [s.node, s.status]))}
              onSelect={setChosen}
              catalog={catalog}
            />
          </ReactFlowProvider>
        </div>
        <ol className="flex flex-wrap gap-1.5 border-t p-3">
          {graph.nodes.map((node) => {
            const state = STATES[byNode[node.id]?.status ?? "none"];
            const Icon = KINDS[node.type].icon;
            return (
              <li key={node.id}>
                <button
                  disabled={!byNode[node.id]}
                  aria-pressed={current === node.id}
                  onClick={() => setChosen(node.id)}
                  className={cn(
                    "flex items-center gap-1.5 rounded-md border px-2 py-1 text-[13px] disabled:opacity-50",
                    current === node.id && "border-primary bg-primary/10",
                  )}
                >
                  <span className={cn("size-2 rounded-full", state.dot)} aria-hidden />
                  <Icon className="size-3.5 text-muted-foreground" aria-hidden />
                  {node.label}
                  <span className="sr-only relative">: {state.label}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </Card>
      {current && byNode[current] && <StepResult step={byNode[current]} label={name(current)} />}
    </div>
  );
}

export function Runs({
  workflowId,
  runId,
  onChoose,
}: {
  workflowId: number;
  runId: number | null;
  onChoose: (id: number) => void;
}) {
  const queryClient = useQueryClient();
  const runs = useQuery({
    queryKey: ["workflow-runs", workflowId],
    queryFn: () => api<WorkflowRun[]>(`/workflow-runs?workflow_id=${workflowId}`),
    refetchInterval: 15_000,
  });
  const shown = runId ?? runs.data?.[0]?.id ?? null;
  const detail = useWorkflowRun(shown);
  const status = detail.data?.run.status;
  // The list and the cards elsewhere show the same status, so they follow along.
  useEffect(() => {
    if (!status) return;
    for (const key of ["workflow-runs", "workflows", "approvals", "notifications"]) {
      void queryClient.invalidateQueries({ queryKey: [key] });
    }
  }, [status, queryClient]);

  if (!runs.data) {
    return (
      <Card>
        <QueryState error={runs.error} retry={runs.refetch} className="h-60" />
      </Card>
    );
  }
  if (!runs.data.length && !runId) {
    return (
      <Card className="px-5 py-8 text-sm">
        This workflow has not run yet. Open “Build” and choose “Run now”.
      </Card>
    );
  }
  return (
    <div className="grid items-start gap-4 xl:grid-cols-[17rem_minmax(0,1fr)]">
      <Card className="max-h-[44rem] overflow-y-auto max-xl:max-h-52">
        <ul aria-label="Runs" className="divide-y">
          {runs.data.map((run) => (
            <li key={run.id}>
              <button
                aria-current={run.id === shown}
                onClick={() => onChoose(run.id)}
                className={cn(
                  "w-full px-4 py-2.5 text-left text-[13px] hover:bg-muted",
                  run.id === shown && "bg-muted",
                )}
              >
                <span className="flex justify-between gap-2">
                  <span className="font-medium">Run {run.id}</span>
                  <span className={STATES[run.status].text}>{STATES[run.status].label}</span>
                </span>
                <span className="text-muted-foreground">
                  {formatMoment(run.created_at)}, {TRIGGER[run.trigger]}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
      {detail.data ? (
        <RunView key={detail.data.run.id} detail={detail.data} />
      ) : (
        <Card>
          <QueryState error={detail.error} retry={detail.refetch} className="h-60" />
        </Card>
      )}
    </div>
  );
}
