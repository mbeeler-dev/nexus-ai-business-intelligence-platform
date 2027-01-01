"use client";

import { useQuery } from "@tanstack/react-query";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";

import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { api, useAssistantStatus, useDataProfile, useMe } from "@/lib/api";
import { formatSpan, formatValue } from "@/lib/format";
import type { AuditEntry } from "@/lib/types";

const noSubscription = () => () => {};

function ThemeSetting() {
  const { theme = "dark", setTheme } = useTheme();
  // The saved theme is only known in the browser, so wait for it before marking a choice.
  const mounted = useSyncExternalStore(
    noSubscription,
    () => true,
    () => false,
  );
  return (
    <Segmented
      label="Theme"
      value={mounted ? theme : ""}
      onChange={setTheme}
      options={[
        { value: "dark", label: "Dark" },
        { value: "light", label: "Light" },
        { value: "system", label: "System" },
      ]}
    />
  );
}

function AuditLog() {
  const query = useQuery({
    queryKey: ["audit"],
    queryFn: () => api<AuditEntry[]>("/organization/audit"),
  });
  return (
    <Card>
      <CardHeader title="Audit log" description="The last 50 recorded actions" />
      {query.data ? (
        <ul className="max-h-96 divide-y overflow-y-auto border-t text-[13px]">
          {query.data.map((entry) => (
            <li key={entry.id} className="flex flex-wrap justify-between gap-x-4 px-5 py-2">
              <span>
                <span className="font-mono">{entry.action}</span>{" "}
                <span className="text-muted-foreground">
                  {Object.entries(entry.detail)
                    .map(([key, value]) => `${key}: ${value ?? "none"}`)
                    .join(", ")}
                </span>
              </span>
              <time dateTime={entry.created_at} className="text-muted-foreground">
                {new Date(entry.created_at).toLocaleString()}
              </time>
            </li>
          ))}
        </ul>
      ) : (
        <QueryState error={query.error} retry={query.refetch} className="h-40" />
      )}
    </Card>
  );
}

export function SettingsView() {
  const { data: me } = useMe();
  const profile = useDataProfile();
  const assistant = useAssistantStatus();
  if (!me) return null;
  return (
    <div className="max-w-3xl space-y-4">
      <h1 className="text-xl font-semibold">Settings</h1>
      <Card>
        <CardHeader title="Account" />
        <dl className="divide-y border-t text-sm">
          {[
            ["Name", me.name],
            ["Email", me.email],
            ["Role", me.role],
            ["Organization", me.organization.name],
          ].map(([label, value]) => (
            <div key={label} className="flex justify-between gap-4 px-5 py-2.5">
              <dt className="text-muted-foreground">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
          <div className="flex items-center justify-between gap-4 px-5 py-2.5">
            <dt className="text-muted-foreground">Theme</dt>
            <dd>
              <ThemeSetting />
            </dd>
          </div>
        </dl>
      </Card>
      <Card>
        <CardHeader
          title="AI model"
          description="Set by the server's environment. Keys are never shown here or sent to the browser."
        />
        {assistant.data ? (
          <div className="border-t px-5 py-3 text-sm">
            <p>
              {assistant.data.mode === "live"
                ? `${assistant.data.provider}, ${assistant.data.model}`
                : "Not in use"}
            </p>
            <p className="mt-0.5 text-muted-foreground">{assistant.data.note}</p>
          </div>
        ) : (
          <QueryState error={assistant.error} retry={assistant.refetch} className="h-12" />
        )}
      </Card>
      <Card>
        <CardHeader
          title="Stored data"
          description={
            profile.data?.history
              ? `${formatSpan(profile.data.history)}${profile.data.is_synthetic ? ". Generated for a fictional company; none of it is real." : ""}`
              : undefined
          }
        />
        {profile.data ? (
          <dl className="grid border-t text-[13px] sm:grid-cols-2">
            {profile.data.tables.map(({ table, rows }) => (
              <div key={table} className="flex justify-between gap-4 border-b px-5 py-2">
                <dt className="font-mono text-muted-foreground">{table}</dt>
                <dd className="tabular-nums">{formatValue(rows, "number")}</dd>
              </div>
            ))}
          </dl>
        ) : (
          <QueryState error={profile.error} retry={profile.refetch} className="h-40" />
        )}
      </Card>
      {(me.role === "admin" || me.role === "owner") && <AuditLog />}
    </div>
  );
}
