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
      {
        slug: "assistant",
        title: "NEXUS Assistant",
        icon: MessagesSquare,
        planned: {
          phase: 2,
          scope: [
            "Chat over your business data with Claude, OpenAI-compatible or local Ollama models",
            "Calls the same metric functions as the Command Center, so numbers match",
            "Separates retrieved facts, calculations, assumptions and recommendations",
          ],
        },
      },
      {
        slug: "workforce",
        title: "AI Workforce",
        icon: Bot,
        planned: {
          phase: 3,
          scope: [
            "Nine agents with restricted tools, budgets and retry limits",
            "A live network of real execution events",
            "Task history, token use and cost per agent",
          ],
        },
      },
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
      {
        slug: "research",
        title: "Market Research",
        icon: Globe,
        planned: { phase: 3, scope: ["Cited reports from authorized public sources"] },
      },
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
      {
        slug: "knowledge",
        title: "Knowledge Base",
        icon: BookOpen,
        planned: {
          phase: 2,
          scope: [
            "PDF, CSV, XLSX, DOCX, TXT and JSON uploads",
            "Hybrid search with passage previews and source citations",
          ],
        },
      },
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
      {
        slug: "approvals",
        title: "Approval Center",
        icon: CircleCheckBig,
        planned: {
          phase: 3,
          scope: [
            "Human sign-off before anything is sent, published or spent",
            "Expiring requests",
          ],
        },
      },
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
