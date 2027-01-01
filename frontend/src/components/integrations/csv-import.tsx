"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Upload } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Segmented } from "@/components/ui/segmented";
import { RowTable } from "@/components/workflows/runs";
import { api } from "@/lib/api";
import { formatMoment } from "@/lib/format";
import type { ImportPreview, Integrations } from "@/lib/types";

const count = (rows: number) => `${rows} ${rows === 1 ? "row" : "rows"}`;

const send = (kind: string, file: File, save: boolean) => {
  const body = new FormData();
  body.set("file", file);
  return api<ImportPreview>(`/imports/${kind}?save=${save}`, { method: "POST", body });
};

export function CsvImport({
  kinds,
  history,
  canImport,
}: {
  kinds: Integrations["imports"];
  history: Integrations["history"];
  canImport: boolean;
}) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState(kinds[0].kind);
  const [file, setFile] = useState<File | null>(null);
  const preview = useMutation({ mutationFn: (chosen: File) => send(kind, chosen, false) });
  const save = useMutation({
    mutationFn: () => send(kind, file as File, true),
    onSuccess: () => {
      setFile(null);
      preview.reset();
      // Imported rows change figures on almost every page.
      return queryClient.invalidateQueries();
    },
  });
  const spec = kinds.find((k) => k.kind === kind) ?? kinds[0];
  const result = preview.data;
  const template = `data:text/csv;charset=utf-8,${encodeURIComponent(`${spec.columns.join(",")}\n${spec.example}\n`)}`;
  const start = () => {
    setFile(null);
    preview.reset();
    save.reset();
  };
  return (
    <Card data-testid="csv-import">
      <CardHeader
        title="CSV files"
        description="Works without any account. Every row is checked first, then all are saved or none."
      />
      <div className="space-y-4 border-t p-5">
        <Segmented
          label="What to import"
          value={kind}
          onChange={(next) => {
            setKind(next);
            start();
          }}
          options={kinds.map((k) => ({ value: k.kind, label: k.title }))}
        />
        <p className="text-sm">{spec.effect}</p>
        <p className="text-[13px] break-words text-muted-foreground">
          Columns: {spec.columns.join(", ")}.
        </p>
        {canImport ? (
          <div className="flex flex-wrap gap-2">
            <Button asChild>
              <label className="cursor-pointer focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-primary">
                <Upload /> Choose a file
                <input
                  type="file"
                  accept=".csv,text/csv"
                  className="sr-only"
                  onChange={(event) => {
                    const chosen = event.target.files?.[0];
                    // Cleared, so that the same file can be chosen again once it is corrected.
                    event.target.value = "";
                    if (!chosen) return;
                    save.reset();
                    setFile(chosen);
                    preview.mutate(chosen);
                  }}
                />
              </label>
            </Button>
            <Button variant="outline" asChild>
              <a href={template} download={`${kind}.csv`}>
                <Download /> Example file
              </a>
            </Button>
          </div>
        ) : (
          <p className="text-[13px]">Importing takes an analyst account.</p>
        )}
        <p role="alert" className="text-sm text-destructive empty:hidden">
          {(preview.error ?? save.error)?.message}
        </p>
        {save.data && (
          <p role="status" className="text-sm text-success">
            Imported. {save.data.added} added, {save.data.updated} updated, {save.data.unchanged}{" "}
            unchanged.
          </p>
        )}
        {file && result && (
          <div className="rounded-lg border" data-testid="import-preview">
            <p className="px-4 py-3 text-sm">
              <span className="font-medium">{file.name}</span>: {count(result.rows)}. {result.added}{" "}
              to add, {result.updated} to update, {result.unchanged} unchanged
              {result.problem_count > 0 && (
                <span className="text-destructive">, {result.problem_count} with a problem</span>
              )}
              .
            </p>
            {result.problem_count > 0 ? (
              <ul className="space-y-1 border-t px-4 py-3 text-[13px]">
                {result.problems.map((p) => (
                  <li key={p.line}>
                    Line {p.line}: {p.message}
                  </li>
                ))}
                {result.problem_count > result.problems.length && (
                  <li>And {result.problem_count - result.problems.length} more.</li>
                )}
                <li className="pt-1 text-muted-foreground">
                  Correct the file and choose it again. Nothing has been saved.
                </li>
              </ul>
            ) : (
              <>
                <div className="border-t px-1 py-1">
                  <RowTable rows={result.sample} label="First rows" />
                </div>
                <div className="flex gap-2 border-t px-4 py-3">
                  <Button
                    disabled={save.isPending || result.added + result.updated === 0}
                    onClick={() => save.mutate()}
                  >
                    Import {count(result.added + result.updated)}
                  </Button>
                  <Button variant="outline" onClick={start}>
                    Discard
                  </Button>
                </div>
              </>
            )}
          </div>
        )}
      </div>
      {history.length > 0 && (
        <ul className="divide-y border-t text-[13px]" aria-label="Earlier imports">
          {history.map((i) => (
            <li key={i.id} className="flex flex-wrap justify-between gap-x-4 px-5 py-2.5">
              <span className="min-w-0 truncate">
                {i.filename} ({kinds.find((k) => k.kind === i.kind)?.title}): {i.added} added,{" "}
                {i.updated} updated
              </span>
              <span className="text-muted-foreground">
                {i.imported_by}, {formatMoment(i.created_at)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
