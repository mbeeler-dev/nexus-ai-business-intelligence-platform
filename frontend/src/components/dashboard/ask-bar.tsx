"use client";

import { useMutation } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Command, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { formatValue } from "@/lib/format";
import type { Answer } from "@/lib/types";

const EXAMPLES = [
  "Which channels are losing money?",
  "Profit last quarter",
  "Revenue by category this year",
];

export function AskBar() {
  const input = useRef<HTMLInputElement>(null);
  const [question, setQuestion] = useState("");
  const ask = useMutation({
    mutationFn: (q: string) => api<Answer>("/ask", { method: "POST", body: { question: q } }),
  });

  useEffect(() => {
    function focus(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        input.current?.focus();
      }
    }
    window.addEventListener("keydown", focus);
    return () => window.removeEventListener("keydown", focus);
  }, []);

  function submit(q: string) {
    setQuestion(q);
    if (q.trim().length >= 3) ask.mutate(q);
  }
  const answer = ask.data;
  const suggestions = answer && !answer.answered ? answer.suggestions : EXAMPLES;

  return (
    <section
      aria-label="Ask about your business"
      className="rounded-xl border border-primary/40 bg-linear-to-r from-primary/12 to-card to-60%"
    >
      <form
        className="flex items-center gap-3 px-4 py-2.5"
        onSubmit={(event) => {
          event.preventDefault();
          submit(question);
        }}
      >
        <Command className="size-4 shrink-0 text-primary-text" aria-hidden />
        <input
          ref={input}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          maxLength={300}
          aria-label="Ask a question about your metrics"
          placeholder="Ask about revenue, profit, retention…"
          className="h-10 min-w-0 flex-1 bg-transparent text-[15px] outline-none placeholder:text-muted-foreground"
        />
        <kbd className="rounded border px-1.5 py-0.5 font-sans text-xs text-muted-foreground max-sm:hidden">
          ⌘K
        </kbd>
        <Button type="submit" size="icon" aria-label="Ask" disabled={ask.isPending}>
          <ArrowRight />
        </Button>
      </form>

      <div aria-live="polite">
        <AnimatePresence initial={false}>
          {(answer || ask.error) && (
            <motion.div
              key="answer"
              initial={{ height: 0, opacity: 0 }}
              animate={{ height: "auto", opacity: 1 }}
              exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.2, ease: "easeOut" }}
              className="overflow-hidden"
            >
              <div
                className="flex gap-4 border-t border-primary/25 px-4 py-3.5"
                data-testid="answer"
              >
                <div className="min-w-0 flex-1">
                  <p className="max-w-[80ch] text-[15px]">{ask.error?.message ?? answer?.text}</p>
                  {answer?.answered && (
                    <>
                      <dl className="mt-3 flex flex-wrap gap-x-7 gap-y-2">
                        {answer.figures.map((f) => (
                          <div key={f.label}>
                            <dt className="text-xs text-muted-foreground">{f.label}</dt>
                            <dd className="text-sm font-medium">{formatValue(f.value, f.unit)}</dd>
                          </div>
                        ))}
                      </dl>
                      <p className="mt-3 text-xs text-muted-foreground">
                        Looked up from stored data, not written by AI. {answer.formula}.
                      </p>
                    </>
                  )}
                </div>
                <button
                  onClick={() => ask.reset()}
                  aria-label="Clear answer"
                  className="self-start rounded-md p-1 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-4" />
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {!answer?.answered && (
        <div className="flex flex-wrap items-center gap-x-1 gap-y-1 px-3 pb-2.5 text-[13px]">
          {suggestions.map((s) => (
            <button
              key={s}
              onClick={() => submit(s)}
              className="rounded-md px-2 py-1 text-muted-foreground transition-colors hover:bg-primary/12 hover:text-foreground"
            >
              {s}
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
