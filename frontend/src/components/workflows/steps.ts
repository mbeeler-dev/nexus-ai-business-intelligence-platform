import {
  Bell,
  CircleCheckBig,
  Database,
  Filter,
  GitBranch,
  type LucideIcon,
  Send,
  Sparkles,
  Zap,
} from "lucide-react";

import type { Branch, Catalog, Step, StepKind, WorkflowGraph } from "@/lib/types";

interface Kind {
  title: string;
  icon: LucideIcon;
  hint: string;
  /** What a new step starts with. The API fills in the rest. */
  defaults: Record<string, unknown>;
  ways: Branch[];
}

export const KINDS: Record<StepKind, Kind> = {
  trigger: {
    title: "Trigger",
    icon: Zap,
    hint: "What starts the workflow",
    defaults: { on: "manual" },
    ways: ["next"],
  },
  data: {
    title: "Read data",
    icon: Database,
    hint: "Reads rows. Never changes any",
    defaults: { source: "metrics", days: 30, limit: 50, retries: 1 },
    ways: ["next", "error"],
  },
  transform: {
    title: "Transform",
    icon: Filter,
    hint: "Filters, sorts, limits or counts rows",
    defaults: { operation: "filter", field: "", compare: "=", value: "" },
    ways: ["next", "error"],
  },
  condition: {
    title: "Condition",
    icon: GitBranch,
    hint: "Takes the yes or the no path",
    defaults: { measure: "count", field: "", compare: ">", value: 0 },
    ways: ["yes", "no", "error"],
  },
  ai: {
    title: "AI",
    icon: Sparkles,
    hint: "Investigates, sorts or drafts",
    defaults: { action: "investigate", instructions: "", retries: 1 },
    ways: ["next", "error"],
  },
  approval: {
    title: "Approval",
    icon: CircleCheckBig,
    hint: "Waits for a person to decide",
    defaults: { message: "", expires_hours: 72 },
    ways: ["yes", "no", "error"],
  },
  action: {
    title: "Action",
    icon: Send,
    hint: "Changes something. Always needs an approval before it",
    defaults: { action: "log_decision", per_row: false, to: "", subject: "", body: "" },
    ways: ["next", "error"],
  },
  notify: {
    title: "Notify",
    icon: Bell,
    hint: "Tells your team inside NEXUS",
    defaults: { subject: "", body: "" },
    ways: ["next", "error"],
  },
};

export const WAYS: Record<Branch, string> = {
  next: "Then",
  yes: "If yes",
  no: "If no",
  error: "If it fails",
};

export const ACTIONS: Record<string, string> = {
  log_decision: "Add to the decision log",
  send_email: "Send an email",
  post_slack: "Post to Slack",
  append_sheet: "Add rows to Google Sheets",
  create_contact: "Create a HubSpot contact",
  send_webhook: "Call a webhook",
};

const TRIGGERS: Record<string, string> = {
  manual: "Started by hand",
  webhook: "When another system calls",
  import: "When new leads are imported",
};
export const TRIGGER_OPTIONS = { ...TRIGGERS, schedule: "On a schedule" };
export const WEEKDAYS = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
  "Sunday",
];

export interface Schedule {
  every: "hour" | "day" | "week" | "month";
  at: string;
  weekday: number;
  day: number;
  timezone: string;
}

export function describeTrigger(graph: WorkflowGraph) {
  const trigger = graph.nodes.find((n) => n.type === "trigger");
  if (!trigger) return "No trigger yet";
  if (trigger.on !== "schedule") return TRIGGERS[trigger.on as string];
  const { every, at, weekday, day, timezone } = trigger.schedule as Schedule;
  const time = at.slice(0, 5);
  const when = {
    hour: `Every hour at :${time.slice(3)}`,
    day: `Every day at ${time}`,
    week: `Every ${WEEKDAYS[weekday]} at ${time}`,
    month: `On day ${day} of each month at ${time}`,
  }[every];
  return every === "hour" ? when : `${when} (${timezone})`;
}

/** One line on a step's card that says what it is set to do. */
export function summarize(step: Step, catalog?: Catalog) {
  switch (step.type) {
    case "trigger":
      return describeTrigger({ nodes: [step], edges: [] });
    case "data":
      return catalog?.sources.find((s) => s.key === step.source)?.title ?? "Choose what to read";
    case "transform":
      if (step.operation === "limit") return `First ${step.count ?? 10}`;
      if (!step.field) return "Choose a field";
      if (step.operation === "filter") return `${step.field} ${step.compare} ${step.value}`;
      return `${step.operation === "sort" ? "Sort by" : "Count by"} ${step.field}`;
    case "condition":
      return `${step.measure === "count" ? "Rows" : `${step.measure} ${step.field}`} ${step.compare} ${step.value}`;
    case "ai":
      return {
        investigate: "Agents investigate",
        classify: "Sort into categories",
        draft: "Write a message per row",
      }[step.action as string];
    case "approval":
      return `Waits up to ${step.expires_hours} hours`;
    case "action":
      return ACTIONS[step.action as string];
    case "notify":
      return "Inside NEXUS";
  }
}

/** The fields that can reach a step, found by walking back along its connections. */
export function fieldsBefore(graph: WorkflowGraph, id: string, catalog?: Catalog): string[] {
  const found = new Set<string>();
  const seen = new Set<string>();
  const visit = (target: string) => {
    for (const edge of graph.edges.filter((e) => e.target === target)) {
      const step = graph.nodes.find((n) => n.id === edge.source);
      if (!step || seen.has(step.id)) continue;
      seen.add(step.id);
      if (step.type === "data") {
        const source = catalog?.sources.find((s) => s.key === step.source);
        Object.keys(source?.fields ?? {}).forEach((f) => found.add(f));
        continue;
      }
      if (step.type === "transform" && step.operation === "group") {
        [step.field as string, "count", "share"].forEach((f) => f && found.add(f));
        continue;
      }
      if (step.type === "ai" && step.action === "classify") found.add("category");
      if (step.type === "ai" && step.action === "draft") found.add("subject").add("body");
      visit(step.id);
    }
  };
  visit(id);
  return [...found];
}

export const STATES = {
  running: { label: "Working", dot: "bg-primary animate-pulse", text: "text-primary-text" },
  waiting: { label: "Waiting for approval", dot: "bg-warning", text: "text-warning" },
  completed: { label: "Done", dot: "bg-success", text: "text-success" },
  failed: { label: "Failed", dot: "bg-destructive", text: "text-destructive" },
  skipped: { label: "Not needed", dot: "bg-border", text: "text-muted-foreground" },
  queued: { label: "Starting", dot: "bg-muted-foreground/50", text: "text-muted-foreground" },
  cancelled: { label: "Cancelled", dot: "bg-warning", text: "text-warning" },
  none: { label: "Not reached", dot: "bg-border", text: "text-muted-foreground" },
};
