"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, QueryState } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { Sheet } from "@/components/ui/sheet";
import { Editor } from "@/components/workflows/editor";
import { Runs } from "@/components/workflows/runs";
import { describeTrigger, KINDS, STATES } from "@/components/workflows/steps";
import { api, useCatalog, useMe, useWorkflows, useWorkforce } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import type { StepKind, Workflow } from "@/lib/types";

const BLANK = {
  name: "New workflow",
  graph: {
    nodes: [{ id: "start", type: "trigger", label: "Start", position: { x: 0, y: 0 } }],
    edges: [],
  },
};

function NewWorkflow({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { data: catalog } = useCatalog();
  const create = useMutation({
    mutationFn: (template: string | null) =>
      template
        ? api<Workflow>("/workflows/from-template", { method: "POST", body: { template } })
        : api<Workflow>("/workflows", { method: "POST", body: BLANK }),
    onSuccess: async (made) => {
      await queryClient.invalidateQueries({ queryKey: ["workflows"] });
      onOpenChange(false);
      router.push(`/workflows?id=${made.id}`);
    },
  });
  const choice =
    "w-full rounded-lg border px-4 py-3 text-left transition-colors hover:border-primary disabled:opacity-50";
  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="New workflow"
      description="Start empty, or from a template that already works."
    >
      <div className="space-y-2 p-5">
        <button className={choice} disabled={create.isPending} onClick={() => create.mutate(null)}>
          <span className="text-sm font-medium">Empty workflow</span>
        </button>
        {catalog?.templates.map((t) => (
          <button
            key={t.key}
            className={choice}
            disabled={create.isPending}
            onClick={() => create.mutate(t.key)}
          >
            <span className="text-sm font-medium">{t.name}</span>
            <span className="mt-0.5 block text-[13px] text-muted-foreground">{t.description}</span>
          </button>
        ))}
        <p role="alert" className="text-sm text-destructive empty:hidden">
          {create.error?.message}
        </p>
      </div>
    </Sheet>
  );
}

function WorkflowCard({ workflow }: { workflow: Workflow }) {
  const { graph, last_run: last } = workflow;
  const kinds = [...new Set(graph.nodes.map((n) => n.type))] as StepKind[];
  return (
    <Card className="relative flex flex-col p-5 transition-colors hover:border-primary/60">
      <div className="flex items-start justify-between gap-3">
        <h2 className="text-[15px] font-semibold">
          {/* The link covers the whole card. */}
          <Link href={`/workflows?id=${workflow.id}`} className="after:absolute after:inset-0">
            {workflow.name}
          </Link>
        </h2>
        <span
          className={
            workflow.enabled
              ? "rounded-md bg-success/12 px-2 py-0.5 text-xs font-medium text-success"
              : "rounded-md bg-muted px-2 py-0.5 text-xs text-muted-foreground"
          }
        >
          {workflow.enabled ? "On" : "Off"}
        </span>
      </div>
      <p className="mt-1 text-[13px] text-muted-foreground">{workflow.description}</p>
      <p className="mt-3 flex items-center gap-1.5 text-muted-foreground">
        {kinds.map((kind) => {
          const Icon = KINDS[kind].icon;
          return (
            <span key={kind} title={KINDS[kind].title}>
              <Icon className="size-4" aria-label={KINDS[kind].title} />
            </span>
          );
        })}
        <span className="ml-1 text-[13px]">{graph.nodes.length} steps</span>
      </p>
      <div className="mt-auto flex flex-wrap justify-between gap-x-4 gap-y-1 border-t pt-3 text-[13px] max-sm:mt-4 sm:mt-4">
        <span>{describeTrigger(graph)}</span>
        {last ? (
          <span className={STATES[last.status].text}>
            {STATES[last.status].label}, {formatMoment(last.created_at)}
          </span>
        ) : (
          <span className="text-muted-foreground">No runs yet</span>
        )}
      </div>
    </Card>
  );
}

export function WorkflowsView() {
  const router = useRouter();
  const params = useSearchParams();
  const { data: me } = useMe();
  const { data: workforce } = useWorkforce();
  const query = useWorkflows();
  const [creating, setCreating] = useState(false);

  const id = Number(params.get("id")) || null;
  const runId = Number(params.get("run")) || null;
  const view = params.get("view") === "runs" || runId ? "runs" : "build";
  const canEdit = Boolean(me && me.role !== "viewer");
  const workflow = query.data?.find((w) => w.id === id);

  const stopped = workforce?.paused && (
    <p className="rounded-lg border border-warning/40 bg-warning/10 px-4 py-2.5 text-sm">
      Automation is stopped. Nothing runs, on schedule or by hand, until an administrator turns it
      back on in the{" "}
      <Link href="/workforce" className="underline">
        AI Workforce
      </Link>
      .
    </p>
  );

  if (!query.data) {
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-60" />
      </Card>
    );
  }
  if (id !== null) {
    const open = (next: Record<string, string>) =>
      router.replace(`/workflows?${new URLSearchParams({ id: String(id), ...next })}`, {
        scroll: false,
      });
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="ghost" size="icon" asChild className="-ml-2">
            <Link href="/workflows" aria-label="All workflows">
              <ArrowLeft />
            </Link>
          </Button>
          <h1 className="mr-auto text-xl font-semibold">
            {workflow?.name ?? "Workflow not found"}
          </h1>
          {workflow && (
            <Segmented
              label="View"
              value={view}
              onChange={(next) => open({ view: next })}
              options={[
                { value: "build", label: "Build" },
                { value: "runs", label: "Runs" },
              ]}
            />
          )}
        </div>
        {stopped}
        {!workflow ? (
          <Card className="px-5 py-8 text-sm">It may have been deleted.</Card>
        ) : (
          <>
            {/* Stays in place behind the runs, so unsaved changes are not lost. */}
            <div hidden={view !== "build"}>
              <Editor
                key={workflow.id}
                workflow={workflow}
                canEdit={canEdit}
                onStarted={(run) => open({ run: String(run.id) })}
              />
            </div>
            {view === "runs" && (
              <Runs
                workflowId={workflow.id}
                runId={runId}
                onChoose={(run) => open({ run: String(run) })}
              />
            )}
          </>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold">Workflow Studio</h1>
          <p className="mt-1 text-[13px] text-muted-foreground">
            {canEdit
              ? "Automate regular work. Anything that leaves NEXUS waits for a person’s approval."
              : "You can open and run these. Changing them takes an analyst account."}
          </p>
        </div>
        {canEdit && (
          <Button onClick={() => setCreating(true)}>
            <Plus /> New workflow
          </Button>
        )}
      </div>
      {stopped}
      <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
        {query.data.map((w) => (
          <WorkflowCard key={w.id} workflow={w} />
        ))}
      </div>
      {!query.data.length && <Card className="px-5 py-8 text-sm">There are no workflows yet.</Card>}
      <NewWorkflow open={creating} onOpenChange={setCreating} />
    </div>
  );
}
