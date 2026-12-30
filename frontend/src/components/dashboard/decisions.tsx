"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Input, Textarea } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { api, useMe } from "@/lib/api";
import { formatDay } from "@/lib/format";
import type { Decision } from "@/lib/types";

export function Decisions() {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const { data: me } = useMe();
  const query = useQuery({ queryKey: ["decisions"], queryFn: () => api<Decision[]>("/decisions") });
  const create = useMutation({
    mutationFn: (body: object) => api<Decision>("/decisions", { method: "POST", body }),
    onSuccess: () => {
      setOpen(false);
      return queryClient.invalidateQueries({ queryKey: ["decisions"] });
    },
  });
  if (!query.data)
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-72" />
      </Card>
    );

  return (
    <Card className="flex min-w-0 flex-col">
      <CardHeader title="Recent decisions" description="Logged by the team">
        {me && me.role !== "viewer" && (
          <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
            <Plus /> Log
          </Button>
        )}
      </CardHeader>
      {query.data.length === 0 && (
        <p className="px-5 pb-5 text-sm text-muted-foreground">No decisions logged yet.</p>
      )}
      <ul className="max-h-96 divide-y overflow-y-auto border-t">
        {query.data.map((d) => (
          <li key={d.id} className="px-5 py-3 text-sm">
            <p className="font-medium">{d.title}</p>
            <p className="mt-0.5 text-[13px] text-muted-foreground">{d.rationale}</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {d.decided_by}, {formatDay(d.decided_on)}
            </p>
          </li>
        ))}
      </ul>
      <Sheet open={open} onOpenChange={setOpen} title="Log a decision">
        <form
          className="space-y-4 px-5 py-5 text-[13px]"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate(Object.fromEntries(new FormData(event.currentTarget)));
          }}
        >
          <label className="block">
            Decision
            <Input name="title" required minLength={3} maxLength={200} className="mt-1.5" />
          </label>
          <label className="block">
            Reason
            <Textarea name="rationale" required minLength={3} maxLength={2000} className="mt-1.5" />
          </label>
          <label className="block">
            Date
            <Input name="decided_on" type="date" required className="mt-1.5" />
          </label>
          {create.error && (
            <p role="alert" className="text-destructive">
              {create.error.message}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={create.isPending}>
            Log decision
          </Button>
        </form>
      </Sheet>
    </Card>
  );
}
