"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { api } from "@/lib/api";
import type { Agent } from "@/lib/types";

const ACTIONS = { log_decision: "Log a decision", send_email: "Send an email" };

function SettingsForm({ agent, canEdit }: { agent: Agent; canEdit: boolean }) {
  const queryClient = useQueryClient();
  const { settings } = agent;
  const save = useMutation({
    mutationFn: (form: FormData) =>
      api(`/agents/${agent.key}/settings`, {
        method: "POST",
        body: {
          enabled: form.get("enabled") === "on",
          max_retries: Number(form.get("max_retries")),
          max_rounds: Number(form.get("max_rounds")),
          token_budget: Number(form.get("token_budget")),
          model: form.get("model") || null,
        },
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["agents"] }),
  });
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate(new FormData(event.currentTarget));
      }}
    >
      <fieldset disabled={!canEdit} className="space-y-3">
        <legend className="mb-2 text-sm font-semibold">Limits</legend>
        <label className="flex items-center gap-2.5">
          <input
            type="checkbox"
            name="enabled"
            defaultChecked={settings.enabled}
            className="size-4 accent-primary-solid"
          />
          Turned on
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label>
            Retries
            <Input
              name="max_retries"
              type="number"
              min={0}
              max={3}
              required
              defaultValue={settings.max_retries}
              className="mt-1.5"
            />
          </label>
          <label>
            Tool rounds
            <Input
              name="max_rounds"
              type="number"
              min={1}
              max={12}
              required
              defaultValue={settings.max_rounds}
              className="mt-1.5"
            />
          </label>
        </div>
        <label className="block">
          Token budget per task
          <Input
            name="token_budget"
            type="number"
            min={1000}
            max={1000000}
            required
            defaultValue={settings.token_budget}
            className="mt-1.5"
          />
        </label>
        <label className="block">
          AI model
          <Input
            name="model"
            maxLength={120}
            placeholder="Same as the assistant"
            defaultValue={settings.model ?? ""}
            className="mt-1.5"
          />
        </label>
        {canEdit ? (
          <Button type="submit" size="sm" disabled={save.isPending}>
            Save
          </Button>
        ) : (
          <p className="text-muted-foreground">Only administrators can change these.</p>
        )}
      </fieldset>
      <p role="status" className="mt-2 text-success empty:hidden">
        {save.isSuccess && "Saved."}
      </p>
      <p role="alert" className="mt-2 text-destructive empty:hidden">
        {save.error?.message}
      </p>
    </form>
  );
}

export function AgentSheet({
  agent,
  canEdit,
  onClose,
}: {
  agent: Agent | undefined;
  canEdit: boolean;
  onClose: () => void;
}) {
  return (
    <Sheet
      open={agent !== undefined}
      onOpenChange={(open) => !open && onClose()}
      title={agent && `${agent.title} agent`}
      description={agent?.role}
    >
      {agent && (
        <div className="space-y-6 p-5 text-[13px]">
          <section>
            <h3 className="text-sm font-semibold">Tools it may use</h3>
            {agent.tools.length === 0 && (
              <p className="mt-1.5 text-muted-foreground">None. It only judges what it is given.</p>
            )}
            <ul className="mt-1.5 space-y-2">
              {agent.tools.map((tool) => (
                <li key={tool.name}>
                  <code className="font-mono text-xs">{tool.name}</code>
                  <p className="text-muted-foreground">{tool.description}</p>
                </li>
              ))}
            </ul>
          </section>
          <section>
            <h3 className="text-sm font-semibold">Actions it may propose</h3>
            <p className="mt-1.5 text-muted-foreground">
              {agent.actions.length
                ? `${agent.actions.map((a) => ACTIONS[a]).join(", ")}. A person has to approve each one.`
                : "None."}
            </p>
          </section>
          <SettingsForm key={agent.key} agent={agent} canEdit={canEdit} />
          {(["input_schema", "output_schema"] as const).map((name) => (
            <details key={name}>
              <summary className="text-sm font-semibold">
                {name === "input_schema" ? "Input format" : "Output format"}
              </summary>
              <pre className="mt-2 overflow-x-auto rounded-lg bg-muted p-3 font-mono text-xs">
                {JSON.stringify(agent[name], null, 2)}
              </pre>
            </details>
          ))}
        </div>
      )}
    </Sheet>
  );
}
