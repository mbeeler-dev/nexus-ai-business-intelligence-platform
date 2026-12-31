"use client";

import Link from "next/link";

import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { useApprovals, useWorkforce } from "@/lib/api";

const plural = (count: number, noun: string) => `${count} ${noun}${count === 1 ? "" : "s"}`;

export function AgentStatus() {
  const workforce = useWorkforce();
  const approvals = useApprovals();
  if (!workforce.data || !approvals.data) {
    return (
      <Card>
        <QueryState
          error={workforce.error ?? approvals.error}
          retry={() => {
            void workforce.refetch();
            void approvals.refetch();
          }}
          className="h-12"
        />
      </Card>
    );
  }
  const { agents, paused } = workforce.data;
  const enabled = agents.filter((a) => a.settings.enabled).length;
  const working = agents.filter((a) => a.working).length;
  const completed = agents.reduce((sum, a) => sum + a.stats.completed, 0);
  const waiting = approvals.data.filter((a) => a.status === "pending").length;
  return (
    <Card data-testid="agent-status">
      <CardHeader title="Agents and approvals" description="Counted from the runs you can see." />
      <div className="flex flex-wrap gap-x-8 gap-y-2 border-t px-5 py-4 text-sm">
        <Link href="/workforce" className="text-primary-text hover:underline">
          {paused
            ? "All agents are stopped"
            : working
              ? `${plural(working, "agent")} working`
              : `${enabled} of ${agents.length} agents ready`}
        </Link>
        <span>{plural(completed, "task")} completed</span>
        <Link href="/approvals" className="text-primary-text hover:underline">
          {plural(waiting, "action")} waiting for approval
        </Link>
      </div>
    </Card>
  );
}
