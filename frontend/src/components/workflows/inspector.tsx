"use client";

import { Plus, Trash2, X } from "lucide-react";
import { type ReactNode, useId } from "react";

import { Button } from "@/components/ui/button";
import { Input, Select, Textarea } from "@/components/ui/input";
import {
  ACTIONS,
  fieldsBefore,
  KINDS,
  type Schedule,
  TRIGGER_OPTIONS,
  WAYS,
  WEEKDAYS,
} from "@/components/workflows/steps";
import type { Branch, Catalog, Step, WorkflowGraph } from "@/lib/types";

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: ReactNode;
  children: ReactNode;
}) {
  return (
    <label className="block text-[13px] font-medium">
      {label}
      <div className="mt-1 font-normal">{children}</div>
      {hint && <span className="mt-1 block text-xs font-normal text-muted-foreground">{hint}</span>}
    </label>
  );
}

const options = (values: Record<string, string>) =>
  Object.entries(values).map(([value, text]) => (
    <option key={value} value={value}>
      {text}
    </option>
  ));

interface Props {
  step: Step;
  change: (settings: Record<string, unknown>) => void;
  /** Field names that reach this step. */
  fields: string[];
  catalog?: Catalog;
}

const text = (value: unknown) => (value as string | undefined) ?? "";

function FieldName({ step, change, fields, label }: Props & { label: string }) {
  const list = useId();
  return (
    <Field label={label}>
      <Input
        list={list}
        value={text(step.field)}
        maxLength={60}
        onChange={(e) => change({ field: e.target.value })}
      />
      <datalist id={list}>
        {fields.map((f) => (
          <option key={f} value={f} />
        ))}
      </datalist>
    </Field>
  );
}

function Numeric({
  step,
  change,
  name,
  label,
  min,
  max,
  initial,
}: Props & { name: string; label: string; min: number; max: number; initial: number }) {
  return (
    <Field label={label}>
      <Input
        type="number"
        min={min}
        max={max}
        value={(step[name] as number | undefined) ?? initial}
        onChange={(e) =>
          change({
            [name]: Math.min(max, Math.max(min, Math.round(e.target.valueAsNumber || min))),
          })
        }
      />
    </Field>
  );
}

const Retries = (props: Props) => (
  <Numeric
    {...props}
    name="retries"
    label="Tries again after a failure"
    min={0}
    max={3}
    initial={1}
  />
);

function Compare({ step, change, extra = false }: Props & { extra?: boolean }) {
  const signs = ["=", "≠", ">", "≥", "<", "≤", ...(extra ? ["contains"] : [])];
  return (
    <Field label="Comparison">
      <Select value={text(step.compare)} onChange={(e) => change({ compare: e.target.value })}>
        {signs.map((s) => (
          <option key={s}>{s}</option>
        ))}
      </Select>
    </Field>
  );
}

/** A message with the placeholders that can be used in it. */
function Message({ step, change, fields, perRow }: Props & { perRow: boolean }) {
  const names = [...(perRow ? fields : []), "count", "list", "text"];
  return (
    <>
      <Field label="Title or subject">
        <Input
          value={text(step.subject)}
          maxLength={200}
          onChange={(e) => change({ subject: e.target.value })}
        />
      </Field>
      <Field label="Message" hint={`You can use ${names.map((n) => `{{${n}}}`).join(", ")}.`}>
        <Textarea
          value={text(step.body)}
          maxLength={4000}
          rows={6}
          onChange={(e) => change({ body: e.target.value })}
        />
      </Field>
    </>
  );
}

const DEFAULT_SCHEDULE: Schedule = {
  every: "week",
  at: "08:00",
  weekday: 0,
  day: 1,
  timezone: "UTC",
};

function TriggerSettings({ step, change }: Props) {
  const schedule = { ...DEFAULT_SCHEDULE, ...(step.schedule as Partial<Schedule>) };
  const set = (part: Partial<Schedule>) => change({ schedule: { ...schedule, ...part } });
  const here = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const zones = [
    ...new Set(["UTC", here, schedule.timezone, ...Intl.supportedValuesOf("timeZone")]),
  ];
  return (
    <>
      <Field label="Starts">
        <Select
          value={text(step.on)}
          onChange={(e) =>
            change(
              e.target.value === "schedule" && step.on !== "schedule"
                ? { on: "schedule", schedule: { ...schedule, timezone: here } }
                : { on: e.target.value },
            )
          }
        >
          {options(TRIGGER_OPTIONS)}
        </Select>
      </Field>
      {step.on === "schedule" && (
        <>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Every">
              <Select
                value={schedule.every}
                onChange={(e) => set({ every: e.target.value as Schedule["every"] })}
              >
                {["hour", "day", "week", "month"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </Select>
            </Field>
            <Field label={schedule.every === "hour" ? "At (minutes count)" : "At"}>
              <Input
                type="time"
                value={schedule.at.slice(0, 5)}
                onChange={(e) => e.target.value && set({ at: e.target.value })}
              />
            </Field>
          </div>
          {schedule.every === "week" && (
            <Field label="On">
              <Select
                value={schedule.weekday}
                onChange={(e) => set({ weekday: Number(e.target.value) })}
              >
                {WEEKDAYS.map((day, i) => (
                  <option key={day} value={i}>
                    {day}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          {schedule.every === "month" && (
            <Field label="Day of the month" hint="28 at most, so that every month has it.">
              <Input
                type="number"
                min={1}
                max={28}
                value={schedule.day}
                onChange={(e) =>
                  set({ day: Math.min(28, Math.max(1, e.target.valueAsNumber || 1)) })
                }
              />
            </Field>
          )}
          <Field label="Time zone">
            <Select value={schedule.timezone} onChange={(e) => set({ timezone: e.target.value })}>
              {zones.map((zone) => (
                <option key={zone}>{zone}</option>
              ))}
            </Select>
          </Field>
        </>
      )}
    </>
  );
}

function AiSettings(props: Props) {
  const { step, change, catalog } = props;
  const categories = (step.categories as { name: string; keywords: string[] }[] | undefined) ?? [];
  const setCategory = (at: number, part: Partial<(typeof categories)[number]>) =>
    change({ categories: categories.map((c, i) => (i === at ? { ...c, ...part } : c)) });
  return (
    <>
      <Field label="What it does">
        <Select value={text(step.action)} onChange={(e) => change({ action: e.target.value })}>
          {options({
            investigate: "Let the agents investigate",
            classify: "Sort rows into categories",
            draft: "Write a message for each row",
          })}
        </Select>
      </Field>
      {step.action !== "classify" && (
        <Field label={step.action === "draft" ? "How to write" : "What to find out"}>
          <Textarea
            value={text(step.instructions)}
            maxLength={500}
            rows={3}
            onChange={(e) => change({ instructions: e.target.value })}
          />
        </Field>
      )}
      {step.action === "draft" && <Message {...props} perRow />}
      {step.action === "classify" && (
        <>
          <FieldName {...props} label="Field with the text" />
          <fieldset className="space-y-2">
            <legend className="text-[13px] font-medium">Categories and their keywords</legend>
            {categories.map((category, i) => (
              <div key={i} className="flex gap-1.5">
                <div className="flex-1 space-y-1.5">
                  <Input
                    aria-label={`Category ${i + 1}`}
                    value={category.name}
                    maxLength={60}
                    onChange={(e) => setCategory(i, { name: e.target.value })}
                  />
                  <Input
                    aria-label={`Keywords for category ${i + 1}, separated by commas`}
                    placeholder="Keywords, separated by commas"
                    defaultValue={category.keywords.join(", ")}
                    onBlur={(e) =>
                      setCategory(i, {
                        keywords: e.target.value
                          .split(",")
                          .map((k) => k.trim())
                          .filter(Boolean),
                      })
                    }
                  />
                </div>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={`Remove category ${i + 1}`}
                  onClick={() => change({ categories: categories.filter((_, at) => at !== i) })}
                >
                  <X />
                </Button>
              </div>
            ))}
            <Button
              variant="outline"
              size="sm"
              disabled={categories.length >= 12}
              onClick={() =>
                change({
                  categories: [
                    ...categories,
                    { name: `Category ${categories.length + 1}`, keywords: [] },
                  ],
                })
              }
            >
              <Plus /> Add category
            </Button>
          </fieldset>
        </>
      )}
      <p className="text-xs text-muted-foreground">
        {catalog?.mode === "live"
          ? "Uses the AI model set on the server."
          : {
              investigate: "No AI model is connected, so the agents follow fixed rules.",
              classify: "No AI model is connected, so rows are sorted by the keywords.",
              draft: "No AI model is connected, so your message is filled in as it stands.",
            }[text(step.action)]}
      </p>
      <Retries {...props} />
    </>
  );
}

function ActionSettings(props: Props) {
  const { step, change, catalog, fields } = props;
  const action = text(step.action);
  const service = catalog?.actions.find((a) => a.key === action);
  const perRow = Boolean(step.per_row);
  const recipient = {
    send_email: "Recipient",
    create_contact: "Email address",
    post_slack: "Channel",
  }[action];
  return (
    <>
      <Field
        label="What it does"
        hint={
          service?.service &&
          (service.account
            ? `Uses ${service.service}: ${service.account}.`
            : `${service.service} is not connected, so this will fail and send nothing.`)
        }
      >
        <Select value={action} onChange={(e) => change({ action: e.target.value })}>
          {options(ACTIONS)}
        </Select>
      </Field>
      <label className="flex items-start gap-2 text-[13px]">
        <input
          type="checkbox"
          checked={perRow}
          onChange={(e) => change({ per_row: e.target.checked })}
          className="mt-0.5 size-4 accent-primary-solid"
        />
        <span>Once for each row, 20 at most</span>
      </label>
      {recipient && (
        <Field
          label={recipient}
          hint={
            perRow && fields.includes("email") && action !== "post_slack"
              ? "{{email}} is each row's address."
              : undefined
          }
        >
          <Input
            value={text(step.to)}
            maxLength={200}
            onChange={(e) => change({ to: e.target.value })}
          />
        </Field>
      )}
      {!["append_sheet", "create_contact"].includes(action) && (
        <Message {...props} perRow={perRow} />
      )}
    </>
  );
}

function Settings(props: Props) {
  const { step, change, catalog, fields } = props;
  switch (step.type) {
    case "trigger":
      return <TriggerSettings {...props} />;
    case "data": {
      const source = catalog?.sources.find((s) => s.key === step.source);
      return (
        <>
          <Field label="Source" hint={source?.description}>
            <Select value={text(step.source)} onChange={(e) => change({ source: e.target.value })}>
              {catalog?.sources.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.title}
                  {!s.ready && " (not connected)"}
                </option>
              ))}
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Numeric {...props} name="days" label="Days back" min={1} max={366} initial={30} />
            <Numeric {...props} name="limit" label="Rows at most" min={1} max={200} initial={50} />
          </div>
          <Retries {...props} />
        </>
      );
    }
    case "transform":
      return (
        <>
          <Field label="What it does">
            <Select
              value={text(step.operation)}
              onChange={(e) => change({ operation: e.target.value })}
            >
              {options({
                filter: "Keep matching rows",
                sort: "Sort rows",
                limit: "Keep the first rows",
                group: "Count rows by a field",
              })}
            </Select>
          </Field>
          {step.operation === "limit" ? (
            <Numeric {...props} name="count" label="Rows to keep" min={1} max={200} initial={10} />
          ) : (
            <FieldName {...props} label="Field" />
          )}
          {step.operation === "filter" && (
            <>
              <Compare {...props} extra />
              <Field label="Value" hint="Chances and shares go from 0 to 1, so 0.4 means 40%.">
                <Input
                  value={text(step.value)}
                  maxLength={200}
                  onChange={(e) => change({ value: e.target.value })}
                />
              </Field>
            </>
          )}
          {step.operation === "sort" && (
            <label className="flex items-center gap-2 text-[13px]">
              <input
                type="checkbox"
                checked={step.descending !== false}
                onChange={(e) => change({ descending: e.target.checked })}
                className="size-4 accent-primary-solid"
              />
              Highest first
            </label>
          )}
        </>
      );
    case "condition":
      return (
        <>
          <Field label="Measure">
            <Select
              value={text(step.measure)}
              onChange={(e) => change({ measure: e.target.value })}
            >
              {options({
                count: "Number of rows",
                sum: "Sum of a field",
                average: "Average of a field",
                largest: "Largest value of a field",
                smallest: "Smallest value of a field",
              })}
            </Select>
          </Field>
          {step.measure !== "count" && <FieldName {...props} label="Field" />}
          <Compare {...props} />
          <Field label="Value">
            <Input
              type="number"
              step="any"
              // Uncontrolled, so that "-" and "0." can be typed on the way to a number.
              defaultValue={step.value as number}
              onChange={(e) =>
                Number.isFinite(e.target.valueAsNumber) && change({ value: e.target.valueAsNumber })
              }
            />
          </Field>
        </>
      );
    case "ai":
      return <AiSettings {...props} />;
    case "approval":
      return (
        <>
          <Field
            label="Note for the person who decides"
            hint="They also see exactly what each connected action will do."
          >
            <Textarea
              value={text(step.message)}
              maxLength={200}
              rows={3}
              onChange={(e) => change({ message: e.target.value })}
            />
          </Field>
          <Numeric
            {...props}
            name="expires_hours"
            label="Counts as a no after (hours)"
            min={1}
            max={168}
            initial={72}
          />
        </>
      );
    case "action":
      return <ActionSettings {...props} />;
    case "notify":
      return <Message {...props} fields={fields} perRow={false} />;
  }
}

/** The same connections as on the canvas, for the keyboard and for small screens. */
function Connections({
  step,
  graph,
  connect,
  disconnect,
}: {
  step: Step;
  graph: WorkflowGraph;
  connect: (target: string, branch: Branch) => void;
  disconnect: (target: string, branch: Branch) => void;
}) {
  const name = (id: string) => graph.nodes.find((n) => n.id === id)?.label ?? id;
  return (
    <div className="space-y-3 border-t pt-4">
      {KINDS[step.type].ways.map((way) => {
        const targets = graph.edges
          .filter((e) => e.source === step.id && e.branch === way)
          .map((e) => e.target);
        const free = graph.nodes.filter(
          (n) => n.id !== step.id && n.type !== "trigger" && !targets.includes(n.id),
        );
        return (
          <div key={way}>
            <Field label={WAYS[way]}>
              <Select
                value=""
                disabled={!free.length}
                onChange={(e) => connect(e.target.value, way)}
              >
                <option value="">{targets.length ? "Also go to…" : "Go to…"}</option>
                {free.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.label}
                  </option>
                ))}
              </Select>
            </Field>
            {targets.map((target) => (
              <p key={target} className="mt-1 flex items-center gap-1 text-[13px]">
                <span className="truncate">→ {name(target)}</span>
                <button
                  type="button"
                  aria-label={`Disconnect ${name(target)}`}
                  onClick={() => disconnect(target, way)}
                  className="ml-auto rounded p-1 text-muted-foreground hover:text-foreground"
                >
                  <X className="size-3.5" />
                </button>
              </p>
            ))}
          </div>
        );
      })}
    </div>
  );
}

export function Inspector({
  step,
  graph,
  catalog,
  change,
  connect,
  disconnect,
  remove,
}: {
  step: Step;
  graph: WorkflowGraph;
  catalog?: Catalog;
  change: (settings: Record<string, unknown>) => void;
  connect: (target: string, branch: Branch) => void;
  disconnect: (target: string, branch: Branch) => void;
  remove: () => void;
}) {
  const kind = KINDS[step.type];
  return (
    <div className="space-y-4 p-5">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-[15px] font-semibold">{kind.title}</h2>
          <p className="text-[13px] text-muted-foreground">{kind.hint}</p>
        </div>
        {step.type !== "trigger" && (
          <Button variant="ghost" size="icon" aria-label="Delete this step" onClick={remove}>
            <Trash2 />
          </Button>
        )}
      </div>
      <Field label="Name">
        <Input
          value={step.label}
          maxLength={80}
          onChange={(e) => change({ label: e.target.value })}
        />
      </Field>
      <Settings
        step={step}
        change={change}
        fields={fieldsBefore(graph, step.id, catalog)}
        catalog={catalog}
      />
      <Connections step={step} graph={graph} connect={connect} disconnect={disconnect} />
    </div>
  );
}
