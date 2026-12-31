import type { Metadata } from "next";
import { Suspense } from "react";

import { WorkforceView } from "@/components/workforce/workforce-view";

export const metadata: Metadata = { title: "AI Workforce" };

export default function Page() {
  return (
    <Suspense>
      <WorkforceView />
    </Suspense>
  );
}
