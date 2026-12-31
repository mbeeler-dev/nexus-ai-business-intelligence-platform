"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUp, History, Plus, Trash2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Message } from "@/components/assistant/message";
import { Button } from "@/components/ui/button";
import { QueryState, Skeleton } from "@/components/ui/card";
import { Textarea } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { api, useAssistantStatus } from "@/lib/api";
import type { AssistantMessage, Conversation } from "@/lib/types";
import { cn } from "@/lib/utils";

const LOOKUPS = [
  "What was our profit last quarter?",
  "Which channels are losing money?",
  "What do we offer when a package shows up late?",
  "Why are LumaForge headlights being returned?",
];
const ANALYSES = [
  "Why did profit change this quarter, and what should we do first?",
  "Does our Paid Social spending follow our own budget rules?",
  "Which supplier could replace LumaForge, and what would we need to check?",
];

function ConversationList({
  current,
  onSelect,
}: {
  current: number | null;
  onSelect: (id: number | null) => void;
}) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["conversations"],
    queryFn: () => api<Conversation[]>("/assistant/conversations"),
  });
  const remove = useMutation({
    mutationFn: (id: number) => api(`/assistant/conversations/${id}`, { method: "DELETE" }),
    onSuccess: (_, id) => {
      if (id === current) onSelect(null);
      return queryClient.invalidateQueries({ queryKey: ["conversations"] });
    },
  });
  return (
    <div className="space-y-3">
      <Button variant="outline" size="sm" className="w-full" onClick={() => onSelect(null)}>
        <Plus /> New conversation
      </Button>
      {remove.error && (
        <p role="alert" className="text-[13px] text-destructive">
          {remove.error.message}
        </p>
      )}
      {!query.data ? (
        <QueryState error={query.error} retry={query.refetch} className="mx-0 h-24" />
      ) : (
        <ul className="space-y-0.5">
          {query.data.map(({ id, title }) => (
            <li
              key={id}
              className={cn(
                "group flex items-center rounded-lg text-[13px]",
                id === current ? "bg-muted" : "text-muted-foreground hover:text-foreground",
              )}
            >
              <button
                onClick={() => onSelect(id)}
                aria-current={id === current ? "true" : undefined}
                className="min-w-0 flex-1 truncate px-2.5 py-2 text-left"
              >
                {title}
              </button>
              <button
                aria-label={`Delete conversation: ${title}`}
                disabled={remove.isPending}
                onClick={() => window.confirm("Delete this conversation?") && remove.mutate(id)}
                className="rounded-md p-2 text-muted-foreground hover:text-destructive"
              >
                <Trash2 className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function AssistantView() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const selected = Number(useSearchParams().get("c")) || null;
  const [question, setQuestion] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const { data: status } = useAssistantStatus();

  const thread = useQuery({
    queryKey: ["conversation", selected],
    queryFn: () => api<AssistantMessage[]>(`/assistant/conversations/${selected}`),
    enabled: selected !== null,
  });
  const ask = useMutation({
    mutationFn: (body: { question: string; conversation_id: number | null }) =>
      api<AssistantMessage>("/assistant/messages", { method: "POST", body }),
    onSuccess: (message, sent) => {
      queryClient.setQueryData<AssistantMessage[]>(
        ["conversation", message.conversation_id],
        (earlier = []) => [...earlier, message],
      );
      void queryClient.invalidateQueries({ queryKey: ["conversations"] });
      if (sent.conversation_id === null) {
        router.replace(`/assistant?c=${message.conversation_id}`, {
          scroll: false,
        });
      }
    },
    // Puts the question back so it can be sent again, unless something new was typed.
    onError: (_, sent) => setQuestion((typed) => typed || sent.question),
  });

  const messages = selected === null ? [] : thread.data;
  const count = messages?.length ?? 0;
  useEffect(() => {
    if (count || ask.isPending) end.current?.scrollIntoView({ block: "end" });
  }, [count, ask.isPending]);

  function select(id: number | null) {
    setHistoryOpen(false);
    ask.reset();
    router.replace(id === null ? "/assistant" : `/assistant?c=${id}`, {
      scroll: false,
    });
  }
  function send(text: string) {
    const trimmed = text.trim();
    if (trimmed.length < 3 || ask.isPending || (selected !== null && !thread.data)) return;
    setQuestion("");
    ask.mutate({ question: trimmed, conversation_id: selected });
  }

  const empty = selected === null && !ask.isPending;
  return (
    <div className="grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <aside aria-label="Conversations" className="sticky top-20 hidden max-h-[calc(100dvh-6.5rem)] self-start overflow-y-auto lg:block">
        <ConversationList current={selected} onSelect={select} />
      </aside>
      <Sheet open={historyOpen} onOpenChange={setHistoryOpen} title="Conversations">
        <div className="p-5">
          <ConversationList current={selected} onSelect={select} />
        </div>
      </Sheet>

      <div className="mx-auto flex min-h-[calc(100dvh-6.5rem)] w-full max-w-3xl flex-col">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h1 className="text-xl font-semibold">NEXUS Assistant</h1>
            {status && (
              <p className="mt-1 text-[13px] text-muted-foreground" data-testid="assistant-mode">
                <span className="font-medium text-foreground">
                  {status.mode === "live" ? `Live AI: ${status.model}. ` : "No AI in use. "}
                </span>
                {status.note}
              </p>
            )}
          </div>
          <Button
            variant="outline"
            size="sm"
            className="lg:hidden"
            onClick={() => setHistoryOpen(true)}
          >
            <History /> History
          </Button>
        </div>

        <div className="flex-1 space-y-8 py-6">
          {empty && status && (
            <div className="pt-[8vh]">
              <h2 className="text-sm font-semibold">Try one of these</h2>
              <ul className="mt-2 divide-y rounded-xl border bg-card">
                {(status.mode === "live" ? ANALYSES : LOOKUPS).map((example) => (
                  <li key={example}>
                    <button
                      onClick={() => send(example)}
                      className="w-full px-4 py-3 text-left text-sm hover:text-primary-text"
                    >
                      {example}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {messages ? (
            messages.map((message) => <Message key={message.id} message={message} />)
          ) : (
            <QueryState error={thread.error} retry={thread.refetch} className="mx-0 h-40" />
          )}
          {ask.isPending && (
            <div className="space-y-3" role="status">
              <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-primary/14 px-4 py-2.5 text-sm whitespace-pre-line">
                {ask.variables.question}
              </p>
              <Skeleton className="h-24 rounded-xl" />
              <span className="sr-only">Looking things up</span>
            </div>
          )}
          <div ref={end} className="scroll-mb-40" />
        </div>

        <form
          className="sticky bottom-0 bg-background pt-2 pb-4"
          onSubmit={(event) => {
            event.preventDefault();
            send(question);
          }}
        >
          {ask.error && (
            <p role="alert" className="pb-2 text-sm text-destructive">
              {ask.error.message}
            </p>
          )}
          <div className="relative">
            <Textarea
              aria-label="Ask a question"
              placeholder="Ask about your metrics or documents"
              value={question}
              maxLength={2000}
              rows={2}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                // Enter while composing Japanese or Chinese text picks a word, so it must not send.
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  send(question);
                }
              }}
              className="min-h-16 resize-none bg-card pr-14"
            />
            <Button
              type="submit"
              size="icon"
              aria-label="Send"
              disabled={question.trim().length < 3 || ask.isPending}
              className="absolute right-2.5 bottom-3.5"
            >
              <ArrowUp />
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
