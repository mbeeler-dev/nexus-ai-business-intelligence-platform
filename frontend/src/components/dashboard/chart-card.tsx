"use client";

import { ChartLine, Table2 } from "lucide-react";
import { type ReactNode, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export interface TableData {
  columns: string[];
  rows: string[][];
}

/** A chart that can always be read as a table instead, so no value depends on hover or colour. */
export function ChartCard({
  title,
  description,
  legend,
  table,
  className,
  children,
  footer,
}: {
  title: string;
  description?: ReactNode;
  legend?: { label: string; color: string; dashed?: boolean }[];
  table?: TableData;
  className?: string;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const [asTable, setAsTable] = useState(false);
  return (
    <Card className={cn("flex min-w-0 flex-col", className)}>
      <CardHeader title={title} description={description}>
        {table && (
          <Button
            variant="ghost"
            size="icon"
            className="-mt-1 -mr-2"
            aria-pressed={asTable}
            aria-label={`Show ${title} as a table`}
            onClick={() => setAsTable(!asTable)}
          >
            {asTable ? <ChartLine /> : <Table2 />}
          </Button>
        )}
      </CardHeader>
      {asTable && table ? (
        <div className="max-h-80 overflow-auto px-5 pb-4">
          <table className="w-full text-[13px] tabular-nums">
            <thead className="sticky top-0 bg-card text-muted-foreground">
              <tr>
                {table.columns.map((column, i) => (
                  <th
                    key={column}
                    className={cn("py-2 font-medium", i ? "text-right" : "text-left")}
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y">
              {table.rows.map((row) => (
                <tr key={row[0]}>
                  {row.map((cell, i) => (
                    <td
                      key={i}
                      className={cn("py-1.5 whitespace-nowrap", i > 0 && "pl-4 text-right")}
                    >
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <>
          {legend && (
            <ul className="flex flex-wrap gap-x-5 gap-y-1 px-5 pb-2 text-[13px] text-muted-foreground">
              {legend.map(({ label, color, dashed }) => (
                <li key={label} className="flex items-center gap-2">
                  <span
                    aria-hidden
                    className={cn("w-4 border-t-2", dashed && "border-dashed")}
                    style={{ borderColor: color }}
                  />
                  {label}
                </li>
              ))}
            </ul>
          )}
          {children}
        </>
      )}
      {footer}
    </Card>
  );
}

export function ChartTooltip({
  title,
  rows,
}: {
  title: string;
  rows: { label: string; value: string; color?: string }[];
}) {
  return (
    <div className="rounded-lg border bg-card px-3 py-2 text-[13px] shadow-lg">
      <p className="mb-1 font-medium">{title}</p>
      {rows.map(({ label, value, color }) => (
        <p key={label} className="flex items-center gap-2">
          <span
            aria-hidden
            className="size-2 rounded-full"
            style={{ background: color ?? "transparent" }}
          />
          <span className="text-muted-foreground">{label}</span>
          <span className="ml-auto pl-4 font-medium tabular-nums">{value}</span>
        </p>
      ))}
    </div>
  );
}

export const axisTick = { fill: "var(--muted-foreground)", fontSize: 12 };
