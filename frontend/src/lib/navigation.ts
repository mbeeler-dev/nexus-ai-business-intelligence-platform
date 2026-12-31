import {
  Bot,
  BookOpen,
  ChartNoAxesCombined,
  CircleCheckBig,
  FlaskConical,
  Gauge,
  Globe,
  Handshake,
  Landmark,
  type LucideIcon,
  Megaphone,
  MessagesSquare,
  Plug,
  Settings,
  Workflow,
} from "lucide-react";

export interface Module {
  slug: string;
  title: string;
  icon: LucideIcon;
  /** Set while the module is not built. The page then says so instead of showing a mockup. */
  planned?: { phase: number; scope: string[] };
}

export const NAVIGATION: { group: string; modules: Module[] }[] = [
  {
    group: "Operate",
    modules: [
      { slug: "", title: "Command Center", icon: Gauge },
      { slug: "assistant", title: "NEXUS Assistant", icon: MessagesSquare },
      { slug: "workforce", title: "AI Workforce", icon: Bot },
    ],
  },
  {
    group: "Intelligence",
    modules: [
      {
        slug: "marketing",
        title: "Marketing Intelligence",
        icon: Megaphone,
        planned: {
          phase: 4,
          scope: ["Campaign returns and budget pacing", "Diminishing-returns analysis by channel"],
        },
      },
      {
        slug: "sales",
        title: "Sales Intelligence",
        icon: Handshake,
        planned: {
          phase: 4,
          scope: ["Wholesale lead pipeline", "Conversion probability with explained drivers"],
        },
      },
      { slug: "research", title: "Market Research", icon: Globe },
      {
        slug: "finance",
        title: "Financial Intelligence",
        icon: Landmark,
        planned: {
          phase: 4,
          scope: ["Full profit and loss by month", "Expense anomaly detection"],
        },
      },
    ],
  },
  {
    group: "Build",
    modules: [
      {
        slug: "workflows",
        title: "Workflow Studio",
        icon: Workflow,
        planned: {
          phase: 5,
          scope: [
            "Drag-and-drop builder with triggers, branches and approvals",
            "Six working templates, scheduling and execution history",
          ],
        },
      },
      { slug: "knowledge", title: "Knowledge Base", icon: BookOpen },
      {
        slug: "simulation",
        title: "Simulation Lab",
        icon: FlaskConical,
        planned: {
          phase: 4,
          scope: [
            "Pricing, budget and retention scenarios",
            "Monte Carlo ranges with every assumption shown",
          ],
        },
      },
    ],
  },
  {
    group: "Govern",
    modules: [
      { slug: "approvals", title: "Approval Center", icon: CircleCheckBig },
      {
        slug: "observatory",
        title: "AI Observatory",
        icon: ChartNoAxesCombined,
        planned: {
          phase: 6,
          scope: ["Latency, tokens, cost and citation checks", "Regression tests on a fixed set"],
        },
      },
      {
        slug: "integrations",
        title: "Integrations",
        icon: Plug,
        planned: {
          phase: 5,
          scope: [
            "CSV import first, then OAuth connections",
            "Marked connected only after a successful test",
          ],
        },
      },
      { slug: "settings", title: "Settings", icon: Settings },
    ],
  },
];

export const MODULES = NAVIGATION.flatMap((section) => section.modules);
