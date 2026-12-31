"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { RunList, RunReport } from "@/components/workforce/run-report";
import { api, useMe, useRun, useWorkforce } from "@/lib/api";
import { formatDay } from "@/lib/format";
import type { KnowledgeDocument, ResearchSources, Run } from "@/lib/types";

function Sources() {
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const query = useQuery({
    queryKey: ["research-sources"],
    queryFn: () => api<ResearchSources>("/research/sources"),
  });
  const add = useMutation({
    mutationFn: (url: string) =>
      api<KnowledgeDocument>("/research/sources", { method: "POST", body: { url } }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["documents"] });
      return queryClient.invalidateQueries({ queryKey: ["research-sources"] });
    },
  });
  if (!query.data) {
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-40" />
      </Card>
    );
  }
  const { sources, allowed_hosts } = query.data;
  return (
    <Card>
      <CardHeader
        title="Sources"
        description={`Public pages saved from ${allowed_hosts.join(", ")}.`}
      />
      {me && me.role !== "viewer" && (
        <form
          className="flex gap-2 border-t px-5 py-4"
          onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            add.mutate(String(new FormData(form).get("url")), { onSuccess: () => form.reset() });
          }}
        >
          <Input
            name="url"
            type="url"
            required
            maxLength={2000}
            aria-label="Address of a public page"
            placeholder={`https://${allowed_hosts[0] ?? "…"}/…`}
          />
          <Button type="submit" variant="outline" disabled={add.isPending}>
            <Plus /> {add.isPending ? "Saving…" : "Add"}
          </Button>
        </form>
      )}
      <p role="alert" className="px-5 pb-4 text-sm text-destructive empty:hidden">
        {add.error?.message}
      </p>
      {sources.length === 0 ? (
        <p className="border-t px-5 py-4 text-sm text-muted-foreground">
          No pages saved yet.
          {me?.role === "viewer" && " An analyst or administrator can add them."}
        </p>
      ) : (
        <ul className="divide-y border-t text-[13px]" data-testid="sources">
          {sources.map((source) => (
            <li key={source.id} className="px-5 py-3">
              <p className="font-medium">{source.title}</p>
              <a
                href={String(source.details.url)}
                target="_blank"
                rel="noreferrer"
                className="break-all text-primary-text underline"
              >
                {source.details.url}
              </a>
              <p className="text-muted-foreground">
                {source.passages} {source.passages === 1 ? "passage" : "passages"}, saved{" "}
                {formatDay(source.created_at)}
              </p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export function ResearchView() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const chosen = Number(useSearchParams().get("run")) || null;
  const { data: workforce } = useWorkforce();
  const runs = useQuery({
    queryKey: ["runs", "research"],
    queryFn: () => api<Run[]>("/runs?kind=research"),
  });
  const selected = chosen ?? runs.data?.[0]?.id ?? null;
  const run = useRun(selected);
  const finished = run.data?.run.finished_at;
  useEffect(() => {
    if (finished) void queryClient.invalidateQueries({ queryKey: ["runs"] });
  }, [finished, queryClient]);
  const select = (id: number) => router.replace(`/research?run=${id}`, { scroll: false });
  const start = useMutation({
    mutationFn: (objective: string) =>
      api<Run>("/runs", { method: "POST", body: { objective, kind: "research" } }),
    onSuccess: (started) => {
      void queryClient.invalidateQueries({ queryKey: ["runs"] });
      select(started.id);
    },
  });
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Market Research</h1>
        {workforce && (
          <p className="mt-1 max-w-2xl text-[13px] text-muted-foreground">
            <span className="font-medium text-foreground">
              {workforce.mode === "live" ? `Live AI: ${workforce.model}. ` : "No AI in use. "}
            </span>
            {workforce.mode === "live"
              ? "The Research agent answers from your saved sources and cites them."
              : "Answers are the closest passages in your saved sources, quoted word for word."}
          </p>
        )}
      </div>
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="space-y-4">
          <Card className="p-5">
            <form
              className="flex gap-2"
              onSubmit={(event) => {
                event.preventDefault();
                start.mutate(String(new FormData(event.currentTarget).get("question")));
              }}
            >
              <Input
                name="question"
                aria-label="Research question"
                placeholder="What do public sources say about…"
                required
                minLength={3}
                maxLength={500}
              />
              <Button type="submit" disabled={start.isPending}>
                <Search /> Research
              </Button>
            </form>
            <p role="alert" className="mt-3 text-sm text-destructive empty:hidden">
              {start.error?.message}
            </p>
          </Card>
          {run.data && <RunReport detail={run.data} />}
          {run.error && (
            <Card>
              <QueryState error={run.error} retry={run.refetch} />
            </Card>
          )}
        </div>
        <div className="space-y-4">
          <Sources />
          {runs.data && runs.data.length > 0 && (
            <Card>
              <CardHeader title="Earlier questions" />
              <RunList runs={runs.data} current={selected} onSelect={select} />
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
