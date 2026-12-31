"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleCheck, CircleX } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { api } from "@/lib/api";
import { formatValue } from "@/lib/format";
import type { Evaluation } from "@/lib/types";

const MODES = {
  hybrid: "Hybrid (in use)",
  semantic: "Meaning only",
  keyword: "Words only",
};

export function EvaluationCard() {
  const query = useQuery({
    queryKey: ["evaluation"],
    queryFn: () => api<Evaluation>("/knowledge/evaluation"),
    enabled: false,
  });
  const { data } = query;
  return (
    <Card>
      <CardHeader
        title="Search quality"
        description="Runs fixed questions about the sample documents through the live search and scores it."
      >
        <Button
          variant="outline"
          size="sm"
          disabled={query.isFetching}
          onClick={() => query.refetch()}
        >
          {query.isFetching ? "Running…" : data ? "Run again" : "Run test"}
        </Button>
      </CardHeader>
      {query.error && !query.isFetching && <QueryState error={query.error} retry={query.refetch} />}
      {data && (
        <div data-testid="evaluation">
          <div className="overflow-x-auto border-t">
            <table className="w-full text-[13px] tabular-nums">
              <thead>
                <tr className="text-left text-muted-foreground [&_th]:px-5 [&_th]:py-2 [&_th]:font-medium">
                  <th scope="col">Search</th>
                  <th scope="col">Right passage first</th>
                  <th scope="col">In top five</th>
                  <th scope="col">Mean reciprocal rank</th>
                  <th scope="col">Unanswerable declined</th>
                </tr>
              </thead>
              <tbody>
                {data.scores.map((score) => (
                  <tr key={score.mode} className="border-t [&_td]:px-5 [&_td]:py-2">
                    <th scope="row" className="px-5 py-2 text-left font-medium">
                      {MODES[score.mode]}
                    </th>
                    <td>{formatValue(score.first, "percent")}</td>
                    <td>{formatValue(score.top_five, "percent")}</td>
                    <td>{score.mean_reciprocal_rank.toFixed(2)}</td>
                    <td>{formatValue(score.declined, "percent")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="border-t px-5 py-3 text-[13px] text-muted-foreground">
            {data.answerable} questions with a known answer and {data.unanswerable} without. The
            search settings were tuned on these same questions, so expect lower scores on yours.
          </p>
          <details className="border-t px-5 py-3 text-[13px]">
            <summary>Every question, with hybrid search</summary>
            <ul className="mt-2 divide-y">
              {data.cases.map((item) => (
                <li key={item.question} className="flex gap-3 py-2">
                  {item.passed ? (
                    <CircleCheck
                      className="mt-0.5 size-4 shrink-0 text-success"
                      aria-label="Pass"
                    />
                  ) : (
                    <CircleX
                      className="mt-0.5 size-4 shrink-0 text-destructive"
                      aria-label="Fail"
                    />
                  )}
                  <span>
                    {item.question}
                    <span className="block text-muted-foreground">
                      {item.expected_document
                        ? item.rank
                          ? `${item.expected_document}, ranked ${item.rank}`
                          : `Expected ${item.expected_document}, got ${item.returned ?? "nothing"}`
                        : item.returned
                          ? `Should return nothing, got ${item.returned}`
                          : "Correctly returned nothing"}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </details>
        </div>
      )}
    </Card>
  );
}
