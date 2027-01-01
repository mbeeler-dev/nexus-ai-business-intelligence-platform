"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { api } from "@/lib/api";
import type { Automation } from "@/lib/types";

const hours = (minutes: number) =>
  minutes < 60 ? `${minutes} min` : `${(minutes / 60).toFixed(1).replace(/\.0$/, "")} hours`;

export function AutomationStatus() {
  const query = useQuery({
    queryKey: ["workflows", "summary"],
    queryFn: () => api<Automation>("/workflows/summary"),
  });
  const { data } = query;
  return (
    <Card data-testid="automation-status">
      <CardHeader title="Workflows" description="Your team's runs over the last 30 days." />
      {!data ? (
        <QueryState error={query.error} retry={query.refetch} className="h-12" />
      ) : (
        <div className="flex flex-wrap gap-x-8 gap-y-2 border-t px-5 py-4 text-sm">
          <Link href="/workflows" className="text-primary-text hover:underline">
            {data.enabled} of {data.workflows} workflows on
          </Link>
          <span>{data.in_progress} in progress</span>
          <span>{data.completed} completed</span>
          <span className={data.failed ? "text-destructive" : undefined}>{data.failed} failed</span>
          <span>
            {data.minutes_saved !== null
              ? `About ${hours(data.minutes_saved)} saved, by your team's own estimates`
              : "Time saved: not estimated. Enter it in a workflow's settings"}
            {data.minutes_saved !== null &&
              data.without_estimate > 0 &&
              ` (${data.without_estimate} runs have none)`}
          </span>
        </div>
      )}
    </Card>
  );
}
