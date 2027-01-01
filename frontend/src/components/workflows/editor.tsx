"use client";

import {
  addEdge,
  type Edge,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Play, Save, Trash2, TriangleAlert } from "lucide-react";
import { useRouter } from "next/navigation";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { Canvas, DRAG_TYPE, type StepNode, toEdge, toNode } from "@/components/workflows/canvas";
import { Field, Inspector } from "@/components/workflows/inspector";
import { describeTrigger, KINDS } from "@/components/workflows/steps";
import { api, useCatalog } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import type {
  Branch,
  Problem,
  Step,
  StepKind,
  Workflow,
  WorkflowGraph,
  WorkflowRun,
} from "@/lib/types";

const toGraph = (nodes: StepNode[], edges: Edge[]): WorkflowGraph => ({
  nodes: nodes.map((n) => ({
    ...n.data.step,
    position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
  })),
  edges: edges.map((e) => ({
    source: e.source,
    target: e.target,
    branch: (e.sourceHandle ?? "next") as Branch,
  })),
});

function WebhookSecret({ workflow }: { workflow: Workflow }) {
  const queryClient = useQueryClient();
  const make = useMutation({
    mutationFn: () =>
      api<{ secret: string }>(`/workflows/${workflow.id}/secret`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["workflows"] }),
  });
  return (
    <div className="space-y-2 border-t pt-4 text-[13px]">
      <h3 className="font-medium">Webhook</h3>
      <p className="break-words text-muted-foreground">
        Send JSON to <code className="text-foreground">POST /api/v1/hooks/{workflow.id}</code>. Sign
        the timestamp, a dot and the body with HMAC-SHA256, and send X-Nexus-Timestamp and
        X-Nexus-Signature.
      </p>
      {make.data && (
        <p>
          Copy the secret now. It is not shown again.
          <code className="mt-1 block rounded-md bg-muted p-2 break-all select-all">
            {make.data.secret}
          </code>
        </p>
      )}
      <Button variant="outline" size="sm" disabled={make.isPending} onClick={() => make.mutate()}>
        <KeyRound /> {workflow.has_webhook_secret ? "Replace the secret" : "Create a secret"}
      </Button>
      <p role="alert" className="text-destructive empty:hidden">
        {make.error?.message}
      </p>
    </div>
  );
}

function Studio({
  workflow,
  canEdit,
  onStarted,
}: {
  workflow: Workflow;
  canEdit: boolean;
  onStarted: (run: WorkflowRun) => void;
}) {
  const router = useRouter();
  const flow = useReactFlow();
  const queryClient = useQueryClient();
  const { data: catalog } = useCatalog();
  const [nodes, setNodes, onNodesChange] = useNodesState<StepNode>(
    workflow.graph.nodes.map(toNode),
  );
  const [edges, setEdges, onEdgesChange] = useEdgesState(workflow.graph.edges.map(toEdge));
  const [details, setDetails] = useState({
    name: workflow.name,
    description: workflow.description,
    minutes_saved: workflow.minutes_saved,
  });
  const graph = useMemo(() => toGraph(nodes, edges), [nodes, edges]);
  const content = JSON.stringify({ ...details, graph });
  // Compared with the first drawing of what is stored, so opening a workflow changes nothing.
  const [stored, setStored] = useState(content);
  const changed = content !== stored;

  // Positions don't matter to the rules, so moving a step asks nothing.
  const checked = useDeferredValue(
    JSON.stringify({ ...graph, nodes: graph.nodes.map((n) => ({ ...n, position: undefined })) }),
  );
  const check = useQuery({
    queryKey: ["workflow-check", checked],
    queryFn: () =>
      api<Problem[]>("/workflows/check", { method: "POST", body: JSON.parse(checked) }),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const problems = check.data ?? workflow.problems;

  const selected = nodes.find((n) => n.selected)?.data.step;
  const selectedId = selected?.id;
  const problem = (id: string) => problems.filter((p) => p.node === id);

  useEffect(() => {
    if (!changed) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changed]);

  const refresh = () => queryClient.invalidateQueries({ queryKey: ["workflows"] });
  const save = useMutation({
    mutationFn: (sent: string) =>
      api<Workflow>(`/workflows/${workflow.id}`, {
        method: "POST",
        body: { ...JSON.parse(sent), version: workflow.version },
      }),
    onSuccess: (_, sent) => {
      setStored(sent);
      return refresh();
    },
  });
  const change = useMutation({
    mutationFn: (enabled: boolean) =>
      api(`/workflows/${workflow.id}/switch`, { method: "POST", body: { enabled } }),
    onSuccess: refresh,
  });
  // One key for each attempt, so that a request sent twice still starts one run.
  const runKey = useRef<string>(null);
  const start = useMutation({
    mutationFn: () => {
      runKey.current ??= crypto.randomUUID();
      return api<WorkflowRun>(`/workflows/${workflow.id}/runs`, {
        method: "POST",
        body: { key: runKey.current },
      });
    },
    onSuccess: (run) => {
      runKey.current = null;
      void queryClient.invalidateQueries({ queryKey: ["workflow-runs", workflow.id] });
      onStarted(run);
    },
  });
  const copy = useMutation({
    mutationFn: () =>
      api<Workflow>("/workflows", {
        method: "POST",
        body: { ...JSON.parse(content), name: `${details.name} (copy)`.slice(0, 120) },
      }),
    onSuccess: async (made) => {
      await refresh();
      router.push(`/workflows?id=${made.id}`);
    },
  });
  const remove = useMutation({
    mutationFn: () => api(`/workflows/${workflow.id}`, { method: "DELETE" }),
    onSuccess: async () => {
      router.push("/workflows");
      await refresh();
    },
  });
  const [removing, setRemoving] = useState(false);

  const connect = (source: string, target: string, branch: Branch) =>
    setEdges((all) => addEdge(toEdge({ source, target, branch }), all));

  function add(kind: StepKind, position?: { x: number; y: number }) {
    // Next to the chosen step, or else the last one, and connected to it if that way is free.
    const from = nodes.find((n) => n.selected) ?? nodes.at(-1);
    const id = `${kind}-${crypto.randomUUID().slice(0, 8)}`;
    const step: Step = {
      id,
      type: kind,
      label: KINDS[kind].title,
      position: position ?? {
        x: from?.position.x ?? 0,
        y: (from?.position.y ?? 0) + 120,
      },
      ...KINDS[kind].defaults,
    };
    setNodes((all) => [
      ...all.map((n) => ({ ...n, selected: false })),
      { ...toNode(step), selected: true },
    ]);
    if (!position) {
      // A step that was clicked may land outside the view. Wait until it has been measured.
      setTimeout(() => void flow.fitView({ padding: "24px", maxZoom: 1, duration: 200 }), 50);
    }
    if (!position && from) {
      const way = KINDS[from.data.step.type].ways[0];
      if (!edges.some((e) => e.source === from.id && e.sourceHandle === way)) {
        connect(from.id, id, way);
      }
    }
  }
  const setStep = (id: string, settings: Record<string, unknown>) =>
    setNodes((all) =>
      all.map((n) => (n.id === id ? { ...n, data: { step: { ...n.data.step, ...settings } } } : n)),
    );
  const select = (id: string | null) =>
    setNodes((all) => all.map((n) => ({ ...n, selected: n.id === id })));

  const automatic = graph.nodes.some((n) => n.type === "trigger" && n.on !== "manual");
  const webhook = graph.nodes.some((n) => n.type === "trigger" && n.on === "webhook");
  const error = [save, change, start, copy, remove].find((m) => m.error)?.error;
  const ready = !changed && problems.length === 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <p className="mr-auto text-[13px] text-muted-foreground" data-testid="schedule">
          {describeTrigger(graph)}.{" "}
          {automatic &&
            (workflow.enabled
              ? workflow.next_run_at
                ? `On. Next run ${formatMoment(workflow.next_run_at)}.`
                : "On."
              : "Turned off, so it only runs by hand.")}{" "}
          Saved by {workflow.saved_by}.
        </p>
        {canEdit && automatic && (
          <Button
            variant="outline"
            disabled={change.isPending || (!workflow.enabled && !ready)}
            onClick={() => change.mutate(!workflow.enabled)}
          >
            {workflow.enabled ? "Turn off" : "Turn on"}
          </Button>
        )}
        {canEdit && (
          <Button
            variant="outline"
            disabled={!changed || save.isPending || !details.name.trim()}
            onClick={() => save.mutate(content)}
          >
            <Save /> {changed ? "Save changes" : "Saved"}
          </Button>
        )}
        <Button disabled={!ready || start.isPending} onClick={() => start.mutate()}>
          <Play /> Run now
        </Button>
      </div>
      <p role="alert" className="text-sm text-destructive empty:hidden">
        {error?.message}
      </p>

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_23rem]">
        <Card className="min-w-0 overflow-hidden">
          {canEdit && (
            <div
              className="flex flex-wrap gap-1.5 border-b p-3"
              role="group"
              aria-label="Add a step"
            >
              {(Object.keys(KINDS) as StepKind[])
                .filter((kind) => kind !== "trigger")
                .map((kind) => {
                  const { icon: Icon, title, hint } = KINDS[kind];
                  return (
                    <Button
                      key={kind}
                      variant="outline"
                      size="sm"
                      title={`${hint}. Click to add, or drag it onto the canvas.`}
                      draggable
                      onDragStart={(event) => event.dataTransfer.setData(DRAG_TYPE, kind)}
                      onClick={() => add(kind)}
                      className="cursor-grab"
                    >
                      <Icon className="text-primary-text" /> {title}
                    </Button>
                  );
                })}
            </div>
          )}
          <Canvas
            label="Workflow canvas. Each step's panel lists the same connections."
            editable={canEdit}
            nodes={nodes}
            edges={edges}
            catalog={catalog}
            faulty={new Set(problems.flatMap((p) => p.node ?? []))}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onConnect={(c) => connect(c.source, c.target, (c.sourceHandle ?? "next") as Branch)}
            onDropStep={add}
            onSelect={select}
          />
          <div className="border-t px-5 py-3 text-[13px]" data-testid="problems">
            {check.error ? (
              <p className="text-warning">{check.error.message}</p>
            ) : problems.length === 0 ? (
              <p className="text-muted-foreground">
                {changed ? "Complete. Save it to run it." : "Complete and ready to run."}
              </p>
            ) : (
              <ul className="space-y-1">
                {problems.map(({ node, message }, i) => (
                  <li key={i} className="flex gap-2">
                    <TriangleAlert className="mt-0.5 size-3.5 shrink-0 text-warning" aria-hidden />
                    {node ? (
                      <button className="text-left underline" onClick={() => select(node)}>
                        {graph.nodes.find((n) => n.id === node)?.label || "Step without a name"}:{" "}
                        {message}
                      </button>
                    ) : (
                      message
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </Card>

        <Card data-testid="inspector">
          <fieldset disabled={!canEdit} className="min-w-0">
            {selected ? (
              <>
                <Inspector
                  // Fields that keep their own text start fresh for each step.
                  key={selectedId}
                  step={selected}
                  graph={graph}
                  catalog={catalog}
                  change={(settings) => setStep(selected.id, settings)}
                  connect={(target, branch) => connect(selected.id, target, branch)}
                  disconnect={(target, branch) =>
                    setEdges((all) =>
                      all.filter((e) => e.id !== `${selected.id}-${branch}-${target}`),
                    )
                  }
                  remove={() => {
                    setNodes((all) => all.filter((n) => n.id !== selected.id));
                    setEdges((all) =>
                      all.filter((e) => e.source !== selected.id && e.target !== selected.id),
                    );
                  }}
                />
                {problem(selected.id).map(({ message }) => (
                  <p key={message} className="px-5 pb-4 text-[13px] text-warning">
                    {message}
                  </p>
                ))}
                {webhook && canEdit && selected.type === "trigger" && (
                  <div className="px-5 pb-5">
                    <WebhookSecret workflow={workflow} />
                  </div>
                )}
              </>
            ) : (
              <div className="space-y-4 p-5">
                <div>
                  <h2 className="text-[15px] font-semibold">Workflow</h2>
                  <p className="text-[13px] text-muted-foreground">
                    Choose a step on the canvas to {canEdit ? "change" : "see"} its settings.
                  </p>
                </div>
                <Field label="Name">
                  <Input
                    value={details.name}
                    maxLength={120}
                    onChange={(e) => setDetails({ ...details, name: e.target.value })}
                  />
                </Field>
                <Field label="Description">
                  <Textarea
                    value={details.description}
                    maxLength={1000}
                    onChange={(e) => setDetails({ ...details, description: e.target.value })}
                  />
                </Field>
                <Field
                  label="Minutes of work one run saves"
                  hint="Your own estimate. The Command Center adds it up for finished runs."
                >
                  <Input
                    type="number"
                    min={1}
                    max={10000}
                    value={details.minutes_saved ?? ""}
                    placeholder="Not estimated"
                    onChange={(e) =>
                      setDetails({
                        ...details,
                        minutes_saved: e.target.value
                          ? Math.min(10000, Math.max(1, Math.round(e.target.valueAsNumber)))
                          : null,
                      })
                    }
                  />
                </Field>
                {canEdit && (
                  <div className="flex flex-wrap gap-2 border-t pt-4">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={copy.isPending}
                      onClick={() => copy.mutate()}
                    >
                      <Copy /> Copy
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      className="text-destructive"
                      disabled={remove.isPending}
                      onClick={() => (removing ? remove.mutate() : setRemoving(true))}
                      onBlur={() => setRemoving(false)}
                    >
                      <Trash2 /> {removing ? "Click again to delete" : "Delete"}
                    </Button>
                  </div>
                )}
              </div>
            )}
          </fieldset>
        </Card>
      </div>
    </div>
  );
}

export const Editor = (props: Parameters<typeof Studio>[0]) => (
  <ReactFlowProvider>
    <Studio {...props} />
  </ReactFlowProvider>
);
