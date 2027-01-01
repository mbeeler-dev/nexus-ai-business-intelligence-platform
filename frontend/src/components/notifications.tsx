"use client";

import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/sheet";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import type { Notification } from "@/lib/types";

const SEEN = "nexus-seen-notification";

/** What workflows told the team. Which ones were seen is remembered in this browser. */
export function Notifications() {
  const [open, setOpen] = useState(false);
  const [seen, setSeen] = useState(() => Number(localStorage.getItem(SEEN)) || 0);
  const { data, error } = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api<Notification[]>("/notifications"),
    refetchInterval: 30_000,
  });
  const unread = data?.filter((n) => n.id > seen).length ?? 0;
  function change(next: boolean) {
    setOpen(next);
    // Marked on closing, so the new ones can still be told apart while reading.
    if (next || !data?.length) return;
    localStorage.setItem(SEEN, String(data[0].id));
    setSeen(data[0].id);
  }
  return (
    <>
      <Button
        variant="ghost"
        size="icon"
        className="relative"
        aria-label={unread ? `Notifications, ${unread} new` : "Notifications"}
        onClick={() => change(true)}
      >
        <Bell />
        {unread > 0 && (
          <span
            aria-hidden
            className="absolute top-1.5 right-1.5 size-2 rounded-full bg-primary ring-2 ring-background"
          />
        )}
      </Button>
      <Sheet open={open} onOpenChange={change} title="Notifications">
        <ul className="mt-4 divide-y border-t">
          {data?.map((n) => (
            <li key={n.id} className="px-5 py-4 text-sm">
              <p className="flex items-baseline justify-between gap-3">
                <span className="font-medium">
                  {n.id > seen && <span className="mr-1.5 text-primary-text">New</span>}
                  {n.title}
                </span>
                <span className="shrink-0 text-xs text-muted-foreground">
                  {formatMoment(n.created_at)}
                </span>
              </p>
              <p className="mt-1 text-[13px] break-words whitespace-pre-line text-muted-foreground">
                {n.text}
              </p>
              <Link
                href={`/workflows?id=${n.workflow_id}&run=${n.workflow_run_id}`}
                onClick={() => change(false)}
                className="mt-1 inline-block text-[13px] text-primary-text underline"
              >
                Open run {n.workflow_run_id}
              </Link>
            </li>
          ))}
        </ul>
        {!data?.length && (
          <p className="px-5 pb-5 text-sm text-muted-foreground">
            {error?.message ?? "Nothing yet. Workflows leave their messages here."}
          </p>
        )}
      </Sheet>
    </>
  );
}
