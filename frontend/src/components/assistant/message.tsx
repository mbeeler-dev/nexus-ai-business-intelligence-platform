"use client";

import {
  Calculator,
  CircleHelp,
  FileText,
  Lightbulb,
  type LucideIcon,
  TriangleAlert,
} from "lucide-react";
import { useState } from "react";

import { Sheet } from "@/components/ui/sheet";
import { formatValue } from "@/lib/format";
import type { AssistantAnswer, AssistantMessage, Source, StatementKind } from "@/lib/types";
import { cn } from "@/lib/utils";

const KINDS: Record<StatementKind, { label: string; icon: LucideIcon; color: string }> = {
  fact: { label: "Fact", icon: FileText, color: "text-primary-text" },
  calculation: { label: "Calculated", icon: Calculator, color: "text-success" },
  assumption: {
    label: "Assumption",
    icon: CircleHelp,
    color: "text-muted-foreground",
  },
  recommendation: {
    label: "Recommendation",
    icon: Lightbulb,
    color: "text-foreground",
  },
  unverified: {
    label: "Not verified",
    icon: TriangleAlert,
    color: "text-warning",
  },
};

function SourceSheet({ source, onClose }: { source: Source | null; onClose: () => void }) {
  return (
    <Sheet
      open={source !== null}
      onOpenChange={(open) => !open && onClose()}
      title={source?.title}
      description={source?.detail}
    >
      {source && (
        <div className="space-y-4 p-5 text-sm">
          {source.text && (
            <blockquote className="border-l-2 border-primary pl-4 leading-relaxed whitespace-pre-line">
              {source.text}
            </blockquote>
          )}
          {source.figures.length > 0 && (
            <dl className="divide-y border-y">
              {source.figures.map((figure, i) => (
                <div key={i} className="flex justify-between gap-4 py-2">
                  <dt className="text-muted-foreground">{figure.label}</dt>
                  <dd className="tabular-nums">{formatValue(figure.value, figure.unit)}</dd>
                </div>
              ))}
            </dl>
          )}
          <p className="text-[13px] text-muted-foreground">
            {source.url
              ? "Quoted from a saved copy of a public page."
              : source.type === "document"
                ? "Quoted from an uploaded document."
                : "Computed from stored records."}
          </p>
          {source.url && (
            <a
              href={source.url}
              target="_blank"
              rel="noreferrer"
              className="block break-all text-primary-text underline"
            >
              {source.url}
            </a>
          )}
        </div>
      )}
    </Sheet>
  );
}

/** `quoted` is set without a model: facts are then passages word for word, not claims. */
export function Statements({ answer, quoted }: { answer: AssistantAnswer; quoted: boolean }) {
  const [open, setOpen] = useState<Source | null>(null);
  const { statements, sources } = answer;
  return (
    <>
      <ul className="divide-y">
        {statements.map((statement, i) => {
          const { label, icon: Icon, color } = KINDS[statement.kind];
          return (
            <li key={i} className="grid gap-x-4 gap-y-1 px-5 py-3.5 sm:grid-cols-[8.5rem_1fr]">
              <p className={cn("flex items-center gap-1.5 self-start text-[13px]", color)}>
                <Icon className="size-3.5" aria-hidden />
                {statement.kind === "fact" && quoted ? "Quote" : label}
              </p>
              <div className="text-sm leading-relaxed whitespace-pre-line">
                {statement.text}{" "}
                {statement.sources.map((id) => {
                  const source = sources.find((s) => s.id === id);
                  return (
                    source && (
                      <button
                        key={id}
                        onClick={() => setOpen(source)}
                        aria-label={`Source: ${source.title}`}
                        className="mr-1 inline-flex max-w-56 rounded-md bg-muted px-1.5 text-xs leading-5 text-muted-foreground hover:text-foreground"
                      >
                        <span className="truncate">{source.title}</span>
                      </button>
                    )
                  );
                })}
              </div>
            </li>
          );
        })}
      </ul>
      <SourceSheet source={open} onClose={() => setOpen(null)} />
    </>
  );
}

function Origin({ message }: { message: AssistantMessage }) {
  const { mode, model, input_tokens, output_tokens, cost_usd, latency_ms } = message;
  if (mode === "deterministic") {
    return <>Looked up, not written by AI · {latency_ms} ms</>;
  }
  const tokens = (input_tokens ?? 0) + (output_tokens ?? 0);
  return (
    <>
      Written by AI ({model}) · {tokens.toLocaleString("en-US")} tokens ·{" "}
      {cost_usd === null ? "cost unknown" : `$${cost_usd.toFixed(4)}`} ·{" "}
      {(latency_ms / 1000).toFixed(1)} s
    </>
  );
}

export function Message({ message }: { message: AssistantMessage }) {
  const { tools, note, error } = message.answer;
  return (
    <article className="space-y-3">
      <h2 className="ml-auto w-fit max-w-[85%] rounded-xl bg-primary/14 px-4 py-2.5 text-sm whitespace-pre-line">
        {message.question}
      </h2>
      <div className="rounded-xl border bg-card" data-testid="reply">
        {error && (
          <p role="alert" className="px-5 py-4 text-sm text-destructive">
            {error}
          </p>
        )}
        {note && <p className="px-5 pt-4 pb-3 text-sm text-muted-foreground">{note}</p>}
        <Statements answer={message.answer} quoted={message.mode === "deterministic"} />
        <footer className="border-t px-5 py-2.5 text-xs text-muted-foreground">
          <Origin message={message} />
          {tools.length > 0 && (
            <details className="mt-1">
              <summary>
                {tools.length === 1 ? "1 lookup" : `${tools.length} lookups`}
                {tools.some((t) => !t.ok) && ", some failed"}
              </summary>
              <ul className="mt-1.5 space-y-1 font-mono break-all">
                {tools.map((tool, i) => (
                  <li key={i}>
                    {tool.name}({JSON.stringify(tool.arguments)}) {tool.ok ? "" : "failed, "}
                    {tool.ms} ms
                  </li>
                ))}
              </ul>
            </details>
          )}
        </footer>
      </div>
    </article>
  );
}
