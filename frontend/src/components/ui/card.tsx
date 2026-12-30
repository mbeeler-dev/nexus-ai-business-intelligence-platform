import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

export function Card({ className, ...props }: ComponentProps<"section">) {
  return <section className={cn("rounded-xl border bg-card", className)} {...props} />;
}

export function CardHeader({
  title,
  description,
  children,
}: {
  title: string;
  description?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <header className="flex items-start justify-between gap-3 px-5 pt-4 pb-3">
      <div className="min-w-0">
        <h2 className="text-[15px] font-semibold">{title}</h2>
        {description && <p className="mt-0.5 text-[13px] text-muted-foreground">{description}</p>}
      </div>
      {children}
    </header>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-md bg-muted", className)} />;
}

/** Loading and failure states for one card, so one broken query never blanks the page. */
export function QueryState({
  error,
  retry,
  className,
}: {
  error: Error | null;
  retry: () => void;
  className?: string;
}) {
  if (!error) return <Skeleton className={cn("m-5", className)} />;
  return (
    <div role="alert" className="px-5 py-8 text-sm">
      <p>{error.message}</p>
      <button onClick={retry} className="mt-2 font-medium text-primary-text underline">
        Try again
      </button>
    </div>
  );
}
