"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, QueryState } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { RowTable } from "@/components/workflows/runs";
import { ACTIONS as WORKFLOW_ACTIONS } from "@/components/workflows/steps";
import { api, useApprovals, useMe, useWorkforce } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import type { Action, Approval, PlannedAction } from "@/lib/types";

const ACTIONS: Record<Action, { label: string; effect: string }> = {
  log_decision: {
    label: "Log a decision",
    effect: "Approving adds this to the decision log, under your name.",
  },
  send_email: {
    label: "Send an email",
    effect: "Approving sends this from the connected Gmail account. Without one, nothing is sent.",
  },
};
const STATUS = {
  pending: "text-foreground",
  approved: "text-success",
  rejected: "text-destructive",
  expired: "text-warning",
};

/** Everything a workflow would do, in full, because that is what gets approved. */
function Planned({ planned }: { planned: PlannedAction }) {
  const { action, account, items } = planned;
  return (
    <div className="mt-3 rounded-lg border" data-testid="planned">
      <p className="px-4 py-2.5 text-[13px]">
        <span className="font-medium">{WORKFLOW_ACTIONS[action]}</span>
        {items.length !== 1 && `, ${items.length} times`}
        {action !== "log_decision" &&
          (account ? (
            <span className="text-muted-foreground"> · using {account}</span>
          ) : (
            <span className="text-warning">
              {" "}
              · the service is not connected, so nothing would be sent
            </span>
          ))}
      </p>
      <ul className="max-h-96 divide-y overflow-y-auto border-t">
        {items.map((item, i) => (
          <li key={i} className="px-4 py-3 text-sm">
            {item.to && <p className="text-[13px] text-muted-foreground">To: {item.to}</p>}
            {item.subject && <p className="font-medium">{item.subject}</p>}
            <p className="break-words whitespace-pre-line">{item.body}</p>
            {item.rows.length > 0 && <RowTable rows={item.rows} label="Rows that are sent" all />}
          </li>
        ))}
      </ul>
    </div>
  );
}

function Request({ approval, canDecide }: { approval: Approval; canDecide: boolean }) {
  const { id, payload, status, agent, run_id, workflow_run_id } = approval;
  const [note, setNote] = useState("");
  const { data: workforce } = useWorkforce();
  const queryClient = useQueryClient();
  const decide = useMutation({
    mutationFn: (approve: boolean) =>
      api<Approval>(`/approvals/${id}`, { method: "POST", body: { approve, note } }),
    onSettled: () => {
      void queryClient.invalidateQueries({ queryKey: ["decisions"] });
      return queryClient.invalidateQueries({ queryKey: ["approvals"] });
    },
  });
  const by = workforce?.agents.find((a) => a.key === agent)?.title ?? agent;
  return (
    <Card data-testid="request">
      <div className="px-5 py-4">
        <p className="flex flex-wrap justify-between gap-x-4 text-[13px] text-muted-foreground">
          <span>
            {payload.action === "workflow" ? (
              "Workflow"
            ) : (
              <>
                {ACTIONS[payload.action].label} · {by} agent
              </>
            )}{" "}
            ·{" "}
            <Link
              href={
                payload.action === "workflow"
                  ? `/workflows?id=${payload.workflow_id}&run=${workflow_run_id}`
                  : `/workforce?run=${run_id}`
              }
              className="text-primary-text underline"
            >
              Run {workflow_run_id ?? run_id}
            </Link>
          </span>
          {status === "pending" ? (
            <span>Expires {formatMoment(approval.expires_at)}</span>
          ) : (
            <span className={STATUS[status]}>
              {status[0].toUpperCase() + status.slice(1)}
              {approval.decided_by &&
                approval.decided_at &&
                ` by ${approval.decided_by}, ${formatMoment(approval.decided_at)}`}
            </span>
          )}
        </p>
        <h2 className="mt-2 text-[15px] font-semibold">{payload.title}</h2>
        {payload.action !== "workflow" && payload.recipient && (
          <p className="mt-1 text-sm">To: {payload.recipient}</p>
        )}
        <p className="mt-1 text-sm whitespace-pre-line">{payload.text}</p>
        {payload.action === "workflow" &&
          payload.actions.map((planned) => <Planned key={planned.node} planned={planned} />)}
        {approval.note && <p className="mt-2 text-[13px]">Note: {approval.note}</p>}
        {approval.result && (
          <p className="mt-2 text-[13px] text-muted-foreground">{approval.result}</p>
        )}
      </div>
      {status === "pending" && (
        <div className="border-t px-5 py-3.5">
          <p className="text-[13px] text-muted-foreground">
            {payload.action === "workflow"
              ? "Approving does exactly what is shown here, once. Rejecting takes the “no” path."
              : ACTIONS[payload.action].effect}
          </p>
          {canDecide ? (
            <div className="mt-3 flex flex-wrap gap-2">
              <Input
                aria-label={`Note on: ${payload.title}`}
                placeholder="Note (optional)"
                value={note}
                maxLength={1000}
                onChange={(event) => setNote(event.target.value)}
                className="min-w-48 flex-1"
              />
              <Button
                variant="outline"
                disabled={decide.isPending}
                onClick={() => decide.mutate(false)}
              >
                <X /> Reject
              </Button>
              <Button disabled={decide.isPending} onClick={() => decide.mutate(true)}>
                <Check /> Approve
              </Button>
            </div>
          ) : (
            <p className="mt-1 text-[13px]">Only administrators can decide.</p>
          )}
          <p role="alert" className="mt-2 text-sm text-destructive empty:hidden">
            {decide.error?.message}
          </p>
        </div>
      )}
    </Card>
  );
}

export function ApprovalsView() {
  const [view, setView] = useState<"pending" | "decided">("pending");
  const { data: me } = useMe();
  const query = useApprovals();
  const shown = query.data?.filter((a) => (a.status === "pending") === (view === "pending"));
  // Oldest first, so a new request never pushes another one under the pointer.
  if (view === "pending") shown?.reverse();
  const canDecide = me?.role === "admin" || me?.role === "owner";
  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Approval Center</h1>
          <p className="mt-1 text-[13px] text-muted-foreground">
            Agents and workflows can only propose. Each action waits here for a person’s answer.
          </p>
        </div>
        <Segmented
          label="Show"
          value={view}
          onChange={setView}
          options={[
            { value: "pending", label: "Waiting" },
            { value: "decided", label: "Decided" },
          ]}
        />
      </div>
      {!shown ? (
        <Card>
          <QueryState error={query.error} retry={query.refetch} className="h-40" />
        </Card>
      ) : shown.length === 0 ? (
        <Card className="px-5 py-8 text-sm">
          <p>{view === "pending" ? "Nothing is waiting for approval." : "Nothing decided yet."}</p>
          {view === "pending" && (
            <p className="mt-1 text-muted-foreground">
              {me?.role === "viewer"
                ? "Runs started from a viewer or demo account can't request actions."
                : "Requests appear when an agent or a workflow wants to act."}{" "}
              <Link href="/workforce" className="text-primary-text underline">
                Open the AI Workforce
              </Link>
            </p>
          )}
        </Card>
      ) : (
        shown.map((a) => <Request key={a.id} approval={a} canDecide={canDecide} />)
      )}
    </div>
  );
}
