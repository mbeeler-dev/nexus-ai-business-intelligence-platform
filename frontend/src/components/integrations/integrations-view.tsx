"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, Plug, RefreshCw, Unplug } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";

import { CsvImport } from "@/components/integrations/csv-import";
import { Button } from "@/components/ui/button";
import { Card, QueryState } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { api, useMe } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import type { Connector, Integrations } from "@/lib/types";

const FAILED: Record<string, string> = {
  expired: "The sign-in took too long or was started in another browser. Try again.",
  declined: "Google reported that access was not allowed. Nothing was connected.",
  test: "Google let you in, but the test afterwards failed. Nothing was connected.",
};

function ConnectSheet({ connector, onClose }: { connector: Connector; onClose: () => void }) {
  const queryClient = useQueryClient();
  const connect = useMutation({
    mutationFn: (values: Record<string, string>) =>
      api<{ sign_in: string | null }>(`/integrations/${connector.key}`, {
        method: "POST",
        body: { values },
      }),
    onSuccess: async ({ sign_in }) => {
      if (sign_in) return window.location.assign(sign_in);
      await queryClient.invalidateQueries({ queryKey: ["integrations"] });
      void queryClient.invalidateQueries({ queryKey: ["workflow-catalog"] });
      onClose();
    },
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    connect.mutate(
      Object.fromEntries(new FormData(event.currentTarget).entries()) as Record<string, string>,
    );
  }
  return (
    <Sheet
      open
      onOpenChange={(open) => !open && onClose()}
      title={`Connect ${connector.title}`}
      description={connector.setup}
    >
      <form className="space-y-4 p-5" onSubmit={submit}>
        {connector.inputs.map((input) => (
          <label key={input.name} className="block text-[13px] font-medium">
            {input.label}
            <Input
              name={input.name}
              type={input.secret ? "password" : "text"}
              autoComplete="off"
              required
              className="mt-1 font-normal"
            />
            {input.hint && (
              <span className="mt-1 block text-xs font-normal text-muted-foreground">
                {input.hint}
              </span>
            )}
          </label>
        ))}
        <p className="text-[13px] text-muted-foreground">
          {connector.google
            ? "After you sign in, NEXUS makes a test call. Only if it works is this connected."
            : "NEXUS makes a test call first. Only if it works is the key saved, encrypted."}
        </p>
        <Button type="submit" disabled={connect.isPending}>
          {connector.google
            ? "Continue with Google"
            : connect.isPending
              ? "Testing"
              : "Test and connect"}
        </Button>
        <p role="alert" className="text-sm text-destructive empty:hidden">
          {connect.error?.message}
        </p>
      </form>
    </Sheet>
  );
}

function Service({
  connector,
  canConnect,
  onConnect,
}: {
  connector: Connector;
  canConnect: boolean;
  onConnect: () => void;
}) {
  const queryClient = useQueryClient();
  const { key, connection } = connector;
  const change = useMutation({
    mutationFn: (what: "test" | "remove") =>
      what === "test"
        ? api(`/integrations/${key}/test`, { method: "POST" })
        : api(`/integrations/${key}`, { method: "DELETE" }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["integrations"] }),
  });
  return (
    <Card className="flex flex-col p-5" data-testid={`service-${key}`}>
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-[15px] font-semibold">{connector.title}</h3>
        <span
          className={
            !connection
              ? "text-[13px] text-muted-foreground"
              : connection.status === "connected"
                ? "text-[13px] font-medium text-success"
                : "text-[13px] font-medium text-destructive"
          }
        >
          {!connection
            ? "Not connected"
            : connection.status === "connected"
              ? "Connected"
              : "Last test failed"}
        </span>
      </div>
      <p className="mt-1 text-[13px] text-muted-foreground">{connector.description}</p>
      {connection && (
        <p className="mt-3 text-[13px]">
          {connection.account}. Tested {formatMoment(connection.tested_at)}, connected by{" "}
          {connection.connected_by}.
          {connection.error && <span className="block text-destructive">{connection.error}</span>}
        </p>
      )}
      {connector.blocked && !connection && (
        <p className="mt-3 text-[13px] break-words text-warning">{connector.blocked}</p>
      )}
      <p role="alert" className="mt-2 text-[13px] text-destructive empty:hidden">
        {change.error?.message}
      </p>
      {canConnect && (
        <div className="mt-auto flex flex-wrap gap-2 pt-4">
          <Button
            variant="outline"
            size="sm"
            disabled={Boolean(connector.blocked)}
            onClick={onConnect}
          >
            <Plug /> {connection ? "Reconnect" : "Connect"}
          </Button>
          {connection && (
            <>
              <Button
                variant="outline"
                size="sm"
                disabled={change.isPending}
                onClick={() => change.mutate("test")}
              >
                <RefreshCw /> Test again
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={change.isPending}
                onClick={() => change.mutate("remove")}
              >
                <Unplug /> Disconnect
              </Button>
            </>
          )}
        </div>
      )}
    </Card>
  );
}

export function IntegrationsView() {
  const params = useSearchParams();
  const { data: me } = useMe();
  const query = useQuery({
    queryKey: ["integrations"],
    queryFn: () => api<Integrations>("/integrations"),
  });
  const [connecting, setConnecting] = useState<Connector | null>(null);
  const { data } = query;
  const failed = params.get("failed");
  const canConnect = me?.role === "admin" || me?.role === "owner";
  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">Integrations</h1>
        <p className="mt-1 text-[13px] text-muted-foreground">
          A service counts as connected only after NEXUS reached it with your key.
        </p>
      </div>
      {failed && (
        <p role="alert" className="rounded-lg border border-destructive/40 px-4 py-2.5 text-sm">
          {FAILED[failed] ?? "The connection did not work. Try again."}
        </p>
      )}
      {!data ? (
        <Card>
          <QueryState error={query.error} retry={query.refetch} className="h-60" />
        </Card>
      ) : (
        <>
          <section className="space-y-3">
            <h2 className="text-sm font-medium">Your own data</h2>
            <Card className="flex flex-wrap items-center gap-3 px-5 py-4 text-sm">
              <Database className="size-4 text-primary-text" aria-hidden />
              <span className="font-medium">NEXUS database</span>
              <span className="text-muted-foreground">
                {data.local_records.toLocaleString("en-US")} orders read just now. Every page
                calculates from it.
              </span>
              <span className="ml-auto text-[13px] font-medium text-success">Connected</span>
            </Card>
            <CsvImport
              kinds={data.imports}
              history={data.history}
              canImport={Boolean(me && me.role !== "viewer")}
            />
          </section>
          <section className="space-y-3">
            <h2 className="text-sm font-medium">Services</h2>
            {!canConnect && (
              <p className="text-[13px] text-muted-foreground">
                Only administrators can connect services.
              </p>
            )}
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
              {data.connectors.map((c) => (
                <Service
                  key={c.key}
                  connector={c}
                  canConnect={canConnect}
                  onConnect={() => setConnecting(c)}
                />
              ))}
            </div>
          </section>
          {connecting && (
            <ConnectSheet connector={connecting} onClose={() => setConnecting(null)} />
          )}
        </>
      )}
    </div>
  );
}
