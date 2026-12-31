import { ArrowDown, ArrowUp } from "lucide-react";

import type { Driver } from "@/lib/types";

/** The inputs that moved one prediction most, strongest first. */
export function Drivers({ drivers }: { drivers: Driver[] }) {
  return (
    <ul className="space-y-0.5 text-left text-muted-foreground">
      {drivers.map(({ label, value, effect }) => {
        const Icon = effect > 0 ? ArrowUp : ArrowDown;
        return (
          <li key={label} className="flex items-center gap-1.5 whitespace-nowrap">
            <Icon className="size-3.5 shrink-0" aria-hidden />
            <span className="sr-only">{effect > 0 ? "Raises" : "Lowers"} the chance:</span>
            {label}: <span className="text-foreground">{value}</span>
          </li>
        );
      })}
    </ul>
  );
}
