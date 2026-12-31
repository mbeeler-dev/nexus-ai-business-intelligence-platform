"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Lock, Search, TriangleAlert, Upload } from "lucide-react";
import { useState } from "react";

import { EvaluationCard } from "@/components/knowledge/evaluation-card";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Sheet } from "@/components/ui/sheet";
import { api, useMe } from "@/lib/api";
import type { DocumentDetail, KnowledgeDocument, PassageHit, Role } from "@/lib/types";

const ROLES: Role[] = ["viewer", "analyst", "admin", "owner"];
const ACCESS: Record<Role, string> = {
  viewer: "Everyone",
  analyst: "Analysts and above",
  admin: "Administrators and owners",
  owner: "Owners only",
};

const formatSize = (bytes: number) =>
  bytes < 1000
    ? `${bytes} B`
    : bytes < 1_000_000
      ? `${Math.round(bytes / 1000)} KB`
      : `${(bytes / 1_000_000).toFixed(1)} MB`;

function Suspicious() {
  return (
    <p className="flex items-center gap-1.5 text-[13px] text-warning">
      <TriangleAlert className="size-3.5 shrink-0" aria-hidden />
      Reads like instructions to an AI. The assistant never receives this passage.
    </p>
  );
}

function UploadForm({ role }: { role: Role }) {
  const queryClient = useQueryClient();
  const upload = useMutation({
    mutationFn: (body: FormData) =>
      api<KnowledgeDocument>("/knowledge/documents", { method: "POST", body }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["documents"] }),
  });
  return (
    <Card>
      <CardHeader
        title="Add a document"
        description="PDF, DOCX, XLSX, CSV, TXT, JSON or HTML, up to 10 MB. Scanned pages without text can't be read."
      />
      <form
        className="grid items-end gap-4 border-t px-5 py-4 md:grid-cols-[1.3fr_1fr_1fr_auto]"
        onSubmit={(event) => {
          event.preventDefault();
          const form = event.currentTarget;
          upload.mutate(new FormData(form), { onSuccess: () => form.reset() });
        }}
      >
        <label className="block text-[13px]">
          File
          <Input
            name="file"
            type="file"
            required
            accept=".pdf,.docx,.xlsx,.csv,.txt,.json,.html"
            className="mt-1.5 py-2 file:mr-3 file:font-medium file:text-primary-text"
          />
        </label>
        <label className="block text-[13px]">
          Title (optional)
          <Input name="title" maxLength={200} placeholder="Uses the file name" className="mt-1.5" />
        </label>
        <label className="block text-[13px]">
          Who can read it
          <select
            name="min_role"
            className="mt-1.5 h-10 w-full rounded-lg border bg-background px-3 text-sm"
          >
            {ROLES.slice(0, ROLES.indexOf(role) + 1).map((value) => (
              <option key={value} value={value}>
                {ACCESS[value]}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" disabled={upload.isPending}>
          <Upload /> {upload.isPending ? "Reading…" : "Upload"}
        </Button>
        <p role="status" className="text-sm empty:hidden md:col-span-4">
          {upload.data &&
            `Added "${upload.data.title}" as ${upload.data.passages} ${upload.data.passages === 1 ? "passage" : "passages"}.`}
        </p>
        <p role="alert" className="text-sm text-destructive empty:hidden md:col-span-4">
          {upload.error?.message}
        </p>
      </form>
    </Card>
  );
}

function SearchCard({ onOpen }: { onOpen: (id: number) => void }) {
  const search = useMutation({
    mutationFn: (question: string) =>
      api<{ hits: PassageHit[] }>("/knowledge/search", {
        method: "POST",
        body: { question },
      }),
  });
  const hits = search.data?.hits;
  return (
    <Card>
      <CardHeader
        title="Search passages"
        description="Matches by meaning and by exact words, in documents you may read."
      />
      <form
        role="search"
        className="flex gap-2 border-t px-5 py-4"
        onSubmit={(event) => {
          event.preventDefault();
          search.mutate(String(new FormData(event.currentTarget).get("question")));
        }}
      >
        <Input
          name="question"
          aria-label="Search your documents"
          placeholder="How long is the warranty on faulty parts?"
          required
          minLength={2}
          maxLength={500}
        />
        {/* Stays enabled: a new question replaces one that is still running. */}
        <Button type="submit" variant="outline">
          <Search /> Search
        </Button>
      </form>
      {search.error && (
        <p role="alert" className="px-5 pb-4 text-sm text-destructive">
          {search.error.message}
        </p>
      )}
      {hits?.length === 0 && (
        <p role="status" className="px-5 pb-4 text-sm text-muted-foreground">
          No passage is close enough to that question.
        </p>
      )}
      {hits && hits.length > 0 && (
        <ol className="divide-y border-t" data-testid="hits">
          {hits.map((hit) => (
            <li key={hit.id} className="space-y-1.5 px-5 py-4">
              <p className="text-[13px] text-muted-foreground">
                <button
                  onClick={() => onOpen(hit.document_id)}
                  className="font-medium text-primary-text hover:underline"
                >
                  {hit.title}
                </button>
                {` · ${hit.location} · similarity ${hit.similarity.toFixed(2)} · `}
                {[
                  hit.meaning_place && `#${hit.meaning_place} by meaning`,
                  hit.word_place && `#${hit.word_place} by words`,
                ]
                  .filter(Boolean)
                  .join(", ")}
              </p>
              <p className="line-clamp-4 text-sm leading-relaxed whitespace-pre-line">{hit.text}</p>
              {hit.suspicious && <Suspicious />}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

function DocumentSheet({
  id,
  canDelete,
  onClose,
}: {
  id: number | null;
  canDelete: boolean;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: ["document", id],
    queryFn: () => api<DocumentDetail>(`/knowledge/documents/${id}`),
    enabled: id !== null,
  });
  const remove = useMutation({
    mutationFn: () => api(`/knowledge/documents/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      onClose();
      return queryClient.invalidateQueries({ queryKey: ["documents"] });
    },
  });
  const document = query.data?.document;
  return (
    <Sheet
      open={id !== null}
      onOpenChange={(open) => !open && onClose()}
      title={document?.title ?? "Document"}
      description={document?.filename}
    >
      {!query.data || !document ? (
        <QueryState error={query.error} retry={query.refetch} className="h-60" />
      ) : (
        <div className="space-y-5 p-5 text-sm">
          <dl className="divide-y border-y text-[13px]">
            {[
              ["Who can read it", ACCESS[document.min_role]],
              ["Added by", document.uploaded_by],
              ["Added", new Date(document.created_at).toLocaleString()],
              ["Size", formatSize(document.size_bytes)],
              ...Object.entries(document.details).map(([key, value]) => [
                key.charAt(0).toUpperCase() + key.slice(1).replaceAll("_", " "),
                String(value),
              ]),
              ["Embedding model", document.embedding_model],
            ].map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4 py-2">
                <dt className="text-muted-foreground">{label}</dt>
                <dd className="text-right break-words">{value}</dd>
              </div>
            ))}
          </dl>
          <ol className="space-y-4">
            {query.data.content.map((passage) => (
              <li key={passage.id} className="space-y-1">
                <p className="text-xs text-muted-foreground">{passage.location}</p>
                <p className="leading-relaxed break-words whitespace-pre-line">{passage.text}</p>
                {passage.suspicious && <Suspicious />}
              </li>
            ))}
          </ol>
          {canDelete && (
            <div>
              <Button
                variant="outline"
                size="sm"
                className="text-destructive"
                disabled={remove.isPending}
                onClick={() =>
                  window.confirm(`Delete "${document.title}"? This can't be undone.`) &&
                  remove.mutate()
                }
              >
                Delete document
              </Button>
              <p role="alert" className="mt-2 text-destructive empty:hidden">
                {remove.error?.message}
              </p>
            </div>
          )}
        </div>
      )}
    </Sheet>
  );
}

export function KnowledgeView() {
  const { data: me } = useMe();
  const [open, setOpen] = useState<number | null>(null);
  const documents = useQuery({
    queryKey: ["documents"],
    queryFn: () => api<KnowledgeDocument[]>("/knowledge/documents"),
  });
  if (!me) return null;
  const level = ROLES.indexOf(me.role);
  return (
    <div className="max-w-5xl space-y-4">
      <h1 className="text-xl font-semibold">Knowledge Base</h1>
      <SearchCard onOpen={setOpen} />
      {level >= ROLES.indexOf("analyst") && <UploadForm role={me.role} />}
      <Card>
        <CardHeader
          title="Documents"
          description={documents.data && `${documents.data.length} you can read`}
        />
        {!documents.data ? (
          <QueryState error={documents.error} retry={documents.refetch} className="h-60" />
        ) : (
          <ul className="divide-y border-t" data-testid="documents">
            {documents.data.map((document) => (
              <li key={document.id}>
                <button
                  onClick={() => setOpen(document.id)}
                  className="flex w-full items-center gap-3 px-5 py-3 text-left text-sm hover:bg-muted/50"
                >
                  <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{document.title}</span>
                    <span className="block text-[13px] text-muted-foreground">
                      {document.kind.toUpperCase()} · {formatSize(document.size_bytes)} ·{" "}
                      {document.passages} {document.passages === 1 ? "passage" : "passages"}
                      {document.is_synthetic && " · synthetic"}
                    </span>
                  </span>
                  {document.suspicious_passages > 0 && (
                    <TriangleAlert
                      className="size-4 shrink-0 text-warning"
                      aria-label="Contains text that reads like instructions to an AI"
                    />
                  )}
                  {document.min_role !== "viewer" && (
                    <span className="flex shrink-0 items-center gap-1.5 text-[13px] text-muted-foreground">
                      <Lock className="size-3.5" aria-hidden />
                      <span className="max-sm:sr-only">{ACCESS[document.min_role]}</span>
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <EvaluationCard />
      <DocumentSheet
        id={open}
        canDelete={level >= ROLES.indexOf("admin")}
        onClose={() => setOpen(null)}
      />
    </div>
  );
}
