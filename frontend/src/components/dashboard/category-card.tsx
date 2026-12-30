"use client";

import type { UseQueryResult } from "@tanstack/react-query";
import { motion } from "framer-motion";

import { Card, CardHeader, QueryState } from "@/components/ui/card";
import { formatCompact } from "@/lib/format";
import type { Breakdown } from "@/lib/types";
import { cn } from "@/lib/utils";

export function CategoryCard({ query }: { query: UseQueryResult<Breakdown> }) {
  if (!query.data)
    return (
      <Card>
        <QueryState error={query.error} retry={query.refetch} className="h-72" />
      </Card>
    );
  const { categories, comparison_period } = query.data;
  const largest = Math.max(...categories.map((c) => c.net_revenue), 1);
  return (
    <Card>
      <CardHeader
        title="Revenue by category"
        description={
          comparison_period
            ? "With change on the comparison period"
            : "No earlier period to compare"
        }
      />
      <table className="mb-3 w-full text-[13px]">
        <thead className="sr-only">
          <tr>
            <th>Category</th>
            <th>Net revenue</th>
            <th>Change</th>
          </tr>
        </thead>
        <tbody>
          {categories.map((c) => (
            <tr key={c.category}>
              <td className="py-1.5 pl-5">
                {c.category}
                <div aria-hidden className="mt-1 h-1 rounded-full bg-muted">
                  <motion.div
                    className="h-full rounded-full bg-primary"
                    initial={{ width: 0 }}
                    animate={{ width: `${(Math.max(c.net_revenue, 0) / largest) * 100}%` }}
                    transition={{ duration: 0.4, ease: "easeOut" }}
                  />
                </div>
              </td>
              <td className="w-20 py-1.5 text-right font-medium tabular-nums">
                {formatCompact(c.net_revenue)}
              </td>
              <td
                className={cn(
                  "w-20 py-1.5 pr-5 text-right",
                  c.change === null
                    ? "text-muted-foreground"
                    : c.change < 0
                      ? "text-destructive"
                      : "text-success",
                )}
              >
                {c.change === null
                  ? "—"
                  : `${c.change < 0 ? "−" : "+"}${Math.abs(c.change * 100).toFixed(0)}%`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}
