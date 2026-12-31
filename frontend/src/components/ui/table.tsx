import type { ComponentProps, ReactNode } from "react";

import { cn } from "@/lib/utils";

/** A wide table scrolls inside its card, by touch or keyboard, and never widens the page.
 * "relative" keeps screen-reader-only text inside the scrolling area too. */
export function Table({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div
      className="relative overflow-x-auto px-5 pb-4"
      tabIndex={0}
      role="group"
      aria-label={label}
    >
      <table className="w-full text-[13px] tabular-nums">{children}</table>
    </div>
  );
}

/** Column headings. The first column holds names; the rest hold figures unless listed as text. */
export function Head({ columns, text = [] }: { columns: string[]; text?: string[] }) {
  return (
    <thead className="border-b text-muted-foreground">
      <tr>
        {columns.map((column, i) => (
          <th
            key={column}
            scope="col"
            className={cn(
              "py-2 font-medium whitespace-nowrap",
              i > 0 && "pl-4",
              i > 0 && !text.includes(column) ? "text-right" : "text-left",
            )}
          >
            {column}
          </th>
        ))}
      </tr>
    </thead>
  );
}

export function Cell({ className, ...props }: ComponentProps<"td">) {
  return <td className={cn("py-2 pl-4 text-right align-top", className)} {...props} />;
}

/** A thin bar for comparing sizes down a column. The figure itself is always written next to it. */
export function Bar({ share, color = "var(--chart-1)" }: { share: number; color?: string }) {
  return (
    <span aria-hidden className="block h-1.5 w-full rounded-full bg-muted">
      <span
        className="block h-full rounded-full transition-[width] duration-300"
        style={{ width: `${Math.min(Math.max(share, 0), 1) * 100}%`, background: color }}
      />
    </span>
  );
}
