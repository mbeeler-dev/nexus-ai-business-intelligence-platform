import type { Metadata } from "next";
import { Suspense } from "react";

import { ResearchView } from "@/components/research/research-view";

export const metadata: Metadata = { title: "Market Research" };

export default function Page() {
  return (
    <Suspense>
      <ResearchView />
    </Suspense>
  );
}
