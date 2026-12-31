"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Bar, Cell, Head, Table } from "@/components/ui/table";
import { api, useMe } from "@/lib/api";
import { formatDay, formatMoment, formatSpan, formatValue } from "@/lib/format";
import type { Evaluation, Model, ModelKind } from "@/lib/types";

const percent = (value: number) => formatValue(value, "percent");
const count = (value: number) => formatValue(value, "number");
const STATUS = { active: "In use", retired: "Replaced", rejected: "Failed its test, not used" };

/** How a model was tested, what it relies on, where it falls short, and every version. */
export function ModelCard({ kind, title }: { kind: ModelKind; title: string }) {
  const client = useQueryClient();
  const role = useMe().data?.role;
  const query = useQuery({
    queryKey: ["models", kind],
    queryFn: () => api<Model>(`/models/${kind}`),
  });
  const train = useMutation({
    mutationFn: () => api<Model>(`/models/${kind}/train`, { method: "POST" }),
    onSuccess: (model) => {
      client.setQueryData(["models", kind], model);
      // The predictions on screen came from the version that was just replaced.
      void client.invalidateQueries({ queryKey: ["predictions", kind] });
    },
  });
  const model = query.data;
  if (!model)
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-40" />
      </Card>
    );
  const { classifier, segments, versions } = model;
  return (
    <Card>
      <CardHeader title={title} description={model.predicts}>
        {role && role !== "viewer" && (
          <Button
            variant="outline"
            size="sm"
            disabled={train.isPending}
            onClick={() => train.mutate()}
          >
            <RefreshCw className={train.isPending ? "animate-spin" : undefined} />
            {train.isPending ? "Training…" : versions.length ? "Retrain" : "Train"}
          </Button>
        )}
      </CardHeader>
      {train.error && (
        <p role="alert" className="px-5 pb-3 text-sm text-destructive">
          {train.error.message}
        </p>
      )}
      {model.shown_version === null ? (
        <p className="px-5 pb-5 text-sm text-muted-foreground">
          Not trained on this workspace&apos;s data yet.
        </p>
      ) : (
        <>
          {!model.in_use && (
            <p className="px-5 pb-3 text-sm text-warning">
              Version {model.shown_version} failed its test, so it is not making predictions.
            </p>
          )}
          {classifier && <ClassifierTest result={classifier} />}
          {segments && (
            <>
              <p className="max-w-[75ch] px-5 pb-2 text-[13px] text-muted-foreground">
                {count(segments.customers)} customers were split into {segments.options[0].groups}{" "}
                to {segments.options.at(-1)?.groups} groups. The number with the clearest separation
                is used. Stability compares groupings learned from two random halves.
              </p>
              <Table label="Group counts tried">
                <Head columns={["Groups", "Separation", "Stability"]} />
                <tbody className="divide-y">
                  {segments.options.map((option) => (
                    <tr key={option.groups}>
                      <td className="py-2">
                        {option.groups}
                        {option.groups === segments.chosen && <Used />}
                      </td>
                      <Cell>{option.separation.toFixed(2)}</Cell>
                      <Cell>{option.stability.toFixed(2)}</Cell>
                    </tr>
                  ))}
                </tbody>
              </Table>
              <p className="px-5 pb-4 text-[13px] text-muted-foreground">
                1 is perfect for both, and 0 is no better than chance.
              </p>
            </>
          )}
        </>
      )}
      <div className="grid gap-x-8 border-t px-5 py-3 text-[13px] lg:grid-cols-2">
        <details>
          <summary className="py-1 font-medium">What it can&apos;t tell you</summary>
          <ul className="mt-1 max-w-[70ch] list-disc space-y-1 pb-2 pl-4 text-muted-foreground">
            {model.limitations.map((limit) => (
              <li key={limit}>{limit}</li>
            ))}
          </ul>
        </details>
        <details>
          <summary className="py-1 font-medium">Versions ({versions.length})</summary>
          <ul className="mt-1 divide-y" data-testid={`versions-${kind}`}>
            {versions.map((v) => (
              <li key={v.version} className="flex flex-wrap justify-between gap-x-4 py-1.5">
                <span>
                  Version {v.version}, {STATUS[v.status].toLowerCase()}
                </span>
                <span className="text-muted-foreground">
                  {v.trained_by}, {formatMoment(v.created_at)}, data to {formatDay(v.data_through)}
                </span>
              </li>
            ))}
          </ul>
        </details>
      </div>
    </Card>
  );
}

const Used = () => <span className="ml-2 text-success">Used</span>;

function ClassifierTest({ result }: { result: Evaluation }) {
  const strongest = Math.max(...result.importance.map((i) => i.auc_drop), 0.001);
  return (
    <>
      <p className="max-w-[80ch] px-5 pb-2 text-[13px] text-muted-foreground">
        Learned from {count(result.trained_rows)} records dated {formatSpan(result.trained_on)},
        then tested on {count(result.tested_rows)} it had never seen, from{" "}
        {formatSpan(result.tested_on)}. Of the tenth it ranked highest,{" "}
        {percent(result.top_tenth_rate)} came true, against {percent(result.base_rate)} overall.
      </p>
      <Table label="Model test results">
        <Head columns={["Method", "Ranking (AUC)", "Average precision", "Probability error"]} />
        <tbody className="divide-y">
          {result.candidates.map((c) => (
            <tr key={c.name}>
              <td className="py-2">
                {c.name}
                {c.used && <Used />}
                <span className="block text-muted-foreground">{c.description}</span>
              </td>
              <Cell>
                {c.auc.toFixed(3)}
                {c.used && (
                  <span className="block whitespace-nowrap text-muted-foreground">
                    {result.auc_low.toFixed(2)} to {result.auc_high.toFixed(2)}
                  </span>
                )}
              </Cell>
              <Cell>{c.average_precision.toFixed(3)}</Cell>
              <Cell>{c.brier.toFixed(3)}</Cell>
            </tr>
          ))}
        </tbody>
      </Table>
      <p className="max-w-[80ch] px-5 pb-4 text-[13px] text-muted-foreground">
        Ranking is the chance that a true case is placed above a false one: 0.5 is guessing, 1 is
        perfect. The probability error is lower when better (Brier score). A version is used only if
        it clearly beats the simple rule. This one leads by {result.gain_low.toFixed(3)} to{" "}
        {result.gain_high.toFixed(3)} (95% range).
      </p>
      <div className="grid gap-x-8 gap-y-4 border-t pt-4 lg:grid-cols-2">
        <section>
          <h3 className="px-5 text-sm font-medium">What it relies on</h3>
          <p className="px-5 pb-2 text-[13px] text-muted-foreground">
            Ranking lost when one input is scrambled
          </p>
          <ul className="space-y-2 px-5 pb-4 text-[13px]">
            {result.importance.map(({ label, auc_drop }) => (
              <li key={label} className="grid grid-cols-[10rem_1fr_3rem] items-center gap-3">
                {label}
                <Bar share={auc_drop / strongest} />
                <span className="text-right tabular-nums">{auc_drop.toFixed(3)}</span>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h3 className="px-5 text-sm font-medium">Do the chances hold up?</h3>
          <p className="px-5 text-[13px] text-muted-foreground">
            Test records in five groups, lowest chance to highest
          </p>
          <Table label="Predicted and actual rates">
            <Head columns={["Records", "Predicted", "Came true"]} />
            <tbody className="divide-y">
              {result.calibration.map((bin) => (
                <tr key={bin.predicted}>
                  <td className="py-1.5">{count(bin.rows)}</td>
                  <Cell className="py-1.5">{percent(bin.predicted)}</Cell>
                  <Cell className="py-1.5">{percent(bin.actual)}</Cell>
                </tr>
              ))}
            </tbody>
          </Table>
        </section>
      </div>
    </>
  );
}
