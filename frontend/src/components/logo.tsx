import { cn } from "@/lib/utils";

/** An N drawn as two paths that meet at a hub: separate sources joined at one decision point. */
export function Logo({ className, wordmark = true }: { className?: string; wordmark?: boolean }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <svg viewBox="4 4 24 24" className="size-7 shrink-0" aria-hidden={wordmark} role="img">
        {!wordmark && <title>NEXUS AI</title>}
        <g fill="none" strokeWidth="3" strokeLinecap="round">
          <path d="M8 24V8l5.2 5.2" stroke="#6366F1" />
          <path d="M24 8v16l-5.2-5.2" stroke="#3B82F6" />
        </g>
        <path d="M16 12.2 19.8 16 16 19.8 12.2 16Z" fill="#10B981" />
      </svg>
      {wordmark && (
        <span className="text-[15px] font-semibold tracking-[0.14em]">
          NEXUS<span className="ml-1.5 font-normal text-muted-foreground">AI</span>
        </span>
      )}
    </span>
  );
}
