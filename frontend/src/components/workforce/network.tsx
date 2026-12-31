"use client";

import "@xyflow/react/dist/style.css";

import {
  Background,
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  Position,
  ReactFlow,
} from "@xyflow/react";
import { useMemo } from "react";

import type { Agent, RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

type State = "off" | "idle" | "working" | "done" | "failed" | "stopped";
type AgentNode = Node<{ title: string; state: State; action: string }, "agent">;

const STATES: Record<State, { label: string; dot: string }> = {
  off: { label: "Turned off", dot: "bg-border" },
  idle: { label: "Not used", dot: "bg-muted-foreground/50" },
  working: { label: "Working", dot: "bg-primary animate-pulse" },
  done: { label: "Finished", dot: "bg-success" },
  failed: { label: "Failed", dot: "bg-destructive" },
  stopped: { label: "Stopped", dot: "bg-warning" },
};

const POSITIONS: Record<string, { x: number; y: number }> = {
  executive: { x: 0, y: 200 },
  marketing: { x: 270, y: 0 },
  sales: { x: 270, y: 80 },
  research: { x: 270, y: 160 },
  financial: { x: 270, y: 240 },
  customer: { x: 270, y: 320 },
  data_science: { x: 270, y: 400 },
  qa: { x: 540, y: 120 },
  governance: { x: 540, y: 280 },
};

function AgentCard({ data }: NodeProps<AgentNode>) {
  const { label, dot } = STATES[data.state];
  const quiet = data.state === "off" || data.state === "idle";
  return (
    <div
      className={cn(
        "w-48 rounded-lg border bg-card px-3 py-2 text-left transition-colors",
        data.state === "working" && "border-primary",
        quiet && "opacity-60",
      )}
    >
      {(["Top", "Left"] as const).map((side) => (
        <Handle
          key={side}
          id={side}
          type="target"
          position={Position[side]}
          className="opacity-0"
        />
      ))}
      <p className="flex items-center gap-2 text-[13px] font-medium">
        <span className={cn("size-2 shrink-0 rounded-full", dot)} aria-hidden />
        {data.title}
      </p>
      <p className="truncate pl-4 text-xs text-muted-foreground">
        {data.state === "working" ? data.action : label}
      </p>
      {(["Top", "Right"] as const).map((side) => (
        <Handle
          key={side}
          id={`${side}-out`}
          type="source"
          position={Position[side]}
          className="opacity-0"
        />
      ))}
    </div>
  );
}

const nodeTypes = { agent: AgentCard };

/** Everything drawn here comes from the run's recorded events; nothing is animated for show. */
function draw(agents: Agent[], events: RunEvent[], ended: boolean) {
  const states: Record<string, State> = {};
  const actions: Record<string, string> = {};
  const edges = new Map<string, Edge>();
  const last = events.at(-1);
  for (const event of events) {
    if (event.kind === "started") states[event.agent] = "working";
    if (event.kind === "finished") states[event.agent] = "done";
    if (event.kind === "failed") states[event.agent] = "failed";
    if (event.kind === "started" || event.kind === "retried") {
      actions[event.agent] = event.kind === "retried" ? "Trying again" : "Working";
    }
    if (event.kind === "tool") actions[event.agent] = event.text;
    if (event.target) {
      const id = `${event.agent}-${event.target}`;
      const back = event.target === "executive";
      const color = event.kind === "proposed" ? "var(--warning)" : "var(--primary)";
      edges.set(id, {
        id,
        source: event.agent,
        target: event.target,
        sourceHandle: back ? "Top-out" : "Right-out",
        targetHandle: back ? "Top" : "Left",
        type: back ? "smoothstep" : "default",
        animated: !ended && event === last,
        style: { stroke: color, strokeWidth: 1.5 },
        markerEnd: { type: MarkerType.ArrowClosed, color },
      });
    }
  }
  const nodes = agents.map((agent): AgentNode => {
    let state = states[agent.key] ?? (agent.settings.enabled ? "idle" : "off");
    if (state === "working" && ended) state = "stopped";
    return {
      id: agent.key,
      type: "agent",
      position: POSITIONS[agent.key],
      data: { title: agent.title, state, action: actions[agent.key] ?? "" },
    };
  });
  return { nodes, edges: [...edges.values()] };
}

export function Network({
  agents,
  events,
  ended,
}: {
  agents: Agent[];
  events: RunEvent[];
  ended: boolean;
}) {
  const { nodes, edges } = useMemo(() => draw(agents, events, ended), [agents, events, ended]);
  return (
    <div
      className="h-[27rem] min-w-[46rem]"
      role="img"
      aria-label="Agent network. The activity list holds the same events as text."
      data-testid="network"
    >
      <ReactFlow
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: "5%" }}
        minZoom={0.3}
        maxZoom={1.4}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        zoomOnScroll={false}
        panOnDrag={false}
        preventScrolling={false}
        style={{ background: "transparent" }}
      >
        <Background gap={24} color="var(--border)" bgColor="transparent" />
      </ReactFlow>
    </div>
  );
}
