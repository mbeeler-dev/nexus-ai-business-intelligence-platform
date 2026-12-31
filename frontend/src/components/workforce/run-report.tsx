"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Square } from "lucide-react";
import Link from "next/link";

import { Statements } from "@/components/assistant/message";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { api } from "@/lib/api";
import { formatCost, formatMoment } from "@/lib/format";
import type { Run, RunDetail, RunStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<RunStatus, { label: string; color: string }> = {
  queued: { label: "Waiting", color: "text-muted-foreground" },
  running: { label: "Working", color: "text-primary-text" },
  completed: { label: "Finished", color: "text-success" },
  failed: { label: "Failed", color: "text-destructive" },
  cancelled: { label: "Stopped", color: "text-warning" },
};

export function RunStatusLabel({ status }: { status: RunStatus }) {
  return <span className={STATUS[status].color}>{STATUS[status].label}</span>;
}

export function RunList({
  runs,
  current,
  onSelect,
}: {
  runs: Run[];
  current: number | null;
  onSelect: (id: number) => void;
}) {
  return (
    <ul className="max-h-96 divide-y overflow-y-auto rounded-b-xl border-t text-[13px]">
      {runs.map((run) => (
        <li key={run.id}>
          <button
            onClick={() => onSelect(run.id)}
            aria-current={run.id === current ? "true" : undefined}
            className={cn("w-full px-5 py-2.5 text-left", run.id === current && "bg-muted")}
          >
            <span className="line-clamp-2">{run.objective}</span>
            <span className="text-xs text-muted-foreground">
              <RunStatusLabel status={run.status} /> · {run.requested_by},{" "}
              {formatMoment(run.created_at)}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

export function RunReport({ detail }: { detail: RunDetail }) {
  const { run, tasks, approvals } = detail;
  const queryClient = useQueryClient();
  const cancel = useMutation({
    mutationFn: () => api(`/runs/${run.id}/cancel`, { method: "POST" }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["run", run.id] }),
  });
  const tokens = tasks.reduce((sum, t) => sum + t.input_tokens + t.output_tokens, 0);
  const cost = tasks.some((t) => t.finished_at && t.cost_usd === null)
    ? null
    : tasks.reduce((sum, t) => sum + (t.cost_usd ?? 0), 0);
  const seconds =
    run.started_at && run.finished_at
      ? (Date.parse(run.finished_at) - Date.parse(run.started_at)) / 1000
      : null;
  return (
    <Card data-testid="report">
      <CardHeader title={run.objective} description={<RunStatusLabel status={run.status} />}>
        {!run.finished_at && (
          <Button
            variant="outline"
            size="sm"
            disabled={cancel.isPending || run.cancel_requested}
            onClick={() => cancel.mutate()}
          >
            <Square /> {run.cancel_requested ? "Stopping…" : "Stop"}
          </Button>
        )}
      </CardHeader>
      <div className="border-t">
        {(run.error ?? cancel.error?.message) && (
          <p role="alert" className="px-5 py-4 text-sm text-destructive">
            {run.error ?? cancel.error?.message}
          </p>
        )}
        {run.answer?.note && (
          <p className="px-5 pt-4 pb-3 text-sm text-muted-foreground">{run.answer.note}</p>
        )}
        {run.answer && <Statements answer={run.answer} quoted={run.mode === "deterministic"} />}
        {!run.finished_at && (
          <p role="status" className="px-5 py-4 text-sm text-muted-foreground">
            The report appears here when the agents finish.
          </p>
        )}
      </div>
      {run.finished_at && (
        <footer className="border-t px-5 py-2.5 text-xs text-muted-foreground">
          {run.mode === "deterministic"
            ? "Fixed lookups and rules, not written by AI"
            : `${run.answer ? "Written by AI" : "Stopped before the report"} · ${tokens.toLocaleString("en-US")} tokens · cost ${formatCost(cost).toLowerCase()}`}
          {seconds !== null && ` · ${seconds.toFixed(1)} s`}
          {approvals.length > 0 && (
            <>
              {" · "}
              <Link href="/approvals" className="text-primary-text underline">
                {approvals.length === 1
                  ? "1 action sent for approval"
                  : `${approvals.length} actions sent for approval`}
              </Link>
            </>
          )}
        </footer>
      )}
    </Card>
  );
}
