"use client";

import "@xyflow/react/dist/style.css";

import {
  Background,
  type Connection,
  Controls,
  type Edge,
  Handle,
  MarkerType,
  type Node,
  type NodeProps,
  type OnEdgesChange,
  type OnNodesChange,
  Position,
  ReactFlow,
  useReactFlow,
} from "@xyflow/react";
import { useTheme } from "next-themes";
import { createContext, type DragEvent, useContext, useId } from "react";

import { KINDS, STATES, summarize } from "@/components/workflows/steps";
import type { Branch, Catalog, Step, StepKind, WorkflowGraph } from "@/lib/types";
import { cn } from "@/lib/utils";

export type StepNode = Node<{ step: Step }, "step">;

interface Extras {
  catalog?: Catalog;
  /** How each step went, when a run is shown. */
  states?: Record<string, keyof typeof STATES>;
  /** Steps that still miss something, while editing. */
  faulty?: Set<string>;
}
const ExtrasContext = createContext<Extras>({});
export const DRAG_TYPE = "application/x-nexus-step";

const BRANCH_COLOR: Record<Branch, string> = {
  next: "var(--muted-foreground)",
  yes: "var(--success)",
  no: "var(--muted-foreground)",
  error: "var(--destructive)",
};
const WAY_OUT: Record<Branch, { position: Position; className: string }> = {
  next: { position: Position.Bottom, className: "" },
  yes: { position: Position.Bottom, className: "!left-[30%] !bg-success" },
  no: { position: Position.Bottom, className: "!left-[70%]" },
  error: { position: Position.Right, className: "!bg-destructive" },
};

export const toEdge = (e: WorkflowGraph["edges"][number]): Edge => ({
  id: `${e.source}-${e.branch}-${e.target}`,
  source: e.source,
  target: e.target,
  sourceHandle: e.branch,
  type: "smoothstep",
  label: { next: undefined, yes: "yes", no: "no", error: "if it fails" }[e.branch],
  labelStyle: { fill: "var(--foreground)", fontSize: 11 },
  labelBgStyle: { fill: "var(--card)" },
  style: {
    stroke: BRANCH_COLOR[e.branch],
    strokeWidth: 1.5,
    strokeDasharray: e.branch === "error" ? "5 4" : undefined,
  },
  markerEnd: { type: MarkerType.ArrowClosed, color: BRANCH_COLOR[e.branch] },
});

export const toNode = (step: Step): StepNode => ({
  id: step.id,
  type: "step",
  position: step.position,
  // A workflow always has its trigger.
  deletable: step.type !== "trigger",
  data: { step },
});

function StepCard({ data: { step }, selected, isConnectable }: NodeProps<StepNode>) {
  const { catalog, states, faulty } = useContext(ExtrasContext);
  const { icon: Icon, title, ways } = KINDS[step.type];
  const state = states && STATES[states[step.id] ?? "none"];
  const quiet = state === STATES.skipped || state === STATES.none;
  const handle = cn("!size-2.5 !border-2 !border-card", !isConnectable && "!opacity-0");
  return (
    <div
      className={cn(
        "w-56 rounded-lg border bg-card px-3 py-2.5 text-left shadow-sm transition-colors",
        selected ? "border-primary ring-1 ring-primary" : faulty?.has(step.id) && "border-warning",
        quiet && "opacity-60",
      )}
    >
      {step.type !== "trigger" && (
        <Handle type="target" position={Position.Top} className={handle} />
      )}
      <p className="flex items-center gap-2 text-xs whitespace-nowrap text-muted-foreground">
        <Icon className="size-3.5 text-primary-text" aria-hidden /> {title}
        {state && (
          <span className="ml-auto flex items-center gap-1.5">
            <span className={cn("size-2 rounded-full", state.dot)} aria-hidden />
            {state === STATES.waiting ? "Waiting" : state.label}
          </span>
        )}
      </p>
      <p className="mt-1 truncate text-[13px] font-medium">{step.label}</p>
      <p className="truncate text-xs text-muted-foreground">{summarize(step, catalog)}</p>
      {ways.map((way) => (
        <Handle
          key={way}
          id={way}
          type="source"
          position={WAY_OUT[way].position}
          className={cn(handle, WAY_OUT[way].className)}
        />
      ))}
    </div>
  );
}

const nodeTypes = { step: StepCard };

export function Canvas({
  nodes,
  edges,
  label,
  editable = false,
  onNodesChange,
  onEdgesChange,
  onConnect,
  onDropStep,
  onSelect,
  className,
  ...extras
}: {
  nodes: StepNode[];
  edges: Edge[];
  label: string;
  editable?: boolean;
  onNodesChange?: OnNodesChange<StepNode>;
  onEdgesChange?: OnEdgesChange;
  onConnect?: (connection: Connection) => void;
  onDropStep?: (kind: StepKind, position: { x: number; y: number }) => void;
  onSelect?: (id: string) => void;
  className?: string;
} & Extras) {
  const { resolvedTheme } = useTheme();
  const flow = useReactFlow();
  const id = useId();
  const allowDrop = (event: DragEvent) => {
    if (editable && event.dataTransfer.types.includes(DRAG_TYPE)) event.preventDefault();
  };
  return (
    <ExtrasContext value={extras}>
      <div
        className={cn("h-[42rem] bg-background max-md:h-[30rem]", className)}
        role="group"
        aria-label={label}
        onDragOver={allowDrop}
        onDrop={(event) => {
          const kind = event.dataTransfer.getData(DRAG_TYPE) as StepKind | "";
          if (!editable || !kind) return;
          event.preventDefault();
          onDropStep?.(
            kind,
            flow.screenToFlowPosition({ x: event.clientX - 100, y: event.clientY - 35 }),
          );
        }}
      >
        <ReactFlow
          // Arrowheads are found by this id, and two canvases can be on one page.
          id={id}
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          forceColorMode={resolvedTheme === "light" ? "light" : "dark"}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          onNodeClick={(_, node) => onSelect?.(node.id)}
          isValidConnection={(c) =>
            c.source !== c.target &&
            !edges.some(
              (e) =>
                e.source === c.source && e.target === c.target && e.sourceHandle === c.sourceHandle,
            )
          }
          nodesDraggable={editable}
          nodesConnectable={editable}
          edgesFocusable={editable}
          deleteKeyCode={editable ? ["Backspace", "Delete"] : null}
          fitView
          fitViewOptions={{ padding: "24px", maxZoom: 1 }}
          minZoom={0.25}
          maxZoom={1.5}
          // The page keeps scrolling over the canvas; zooming has its own buttons.
          zoomOnScroll={false}
          preventScrolling={false}
          style={{ background: "transparent" }}
        >
          <Background gap={20} color="var(--border)" bgColor="transparent" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
    </ExtrasContext>
  );
}
