import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { useDataProfile } from "@/lib/api";
import { addDays } from "@/lib/format";
import type { Comparison } from "@/lib/types";

export const RANGES = [
  { value: "30d", label: "30 days", days: 30 },
  { value: "90d", label: "90 days", days: 90 },
  { value: "12m", label: "12 months", days: 365 },
  { value: "all", label: "All", days: null },
  { value: "custom", label: "Custom", days: null },
] as const;
export type Range = (typeof RANGES)[number]["value"];

/** Dashboard filters live in the URL, so a view can be bookmarked or shared. */
export function useFilters() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const history = useDataProfile().data?.history;

  const preset = RANGES.find((r) => r.value === params.get("range")) ?? RANGES[1];
  const compare: Comparison = params.get("compare") === "previous" ? "previous" : "year";
  const end = (preset.value === "custom" && params.get("end")) || history?.end || "";
  let start = history?.start ?? "";
  if (preset.value === "custom") start = params.get("start") ?? start;
  else if (preset.days && end) start = addDays(end, 1 - preset.days);

  function update(changes: Record<string, string>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) next.set(key, value);
    router.replace(`${pathname}?${next}`, { scroll: false });
  }
  return { range: preset.value, start, end, compare, history, update };
}
