import type { Metadata } from "next";
import { Suspense } from "react";

import { AssistantView } from "@/components/assistant/assistant-view";

export const metadata: Metadata = { title: "NEXUS Assistant" };

export default function Page() {
  return (
    <Suspense>
      <AssistantView />
    </Suspense>
  );
}
