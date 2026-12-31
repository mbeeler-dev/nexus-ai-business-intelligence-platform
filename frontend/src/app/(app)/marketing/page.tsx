import type { Metadata } from "next";
import { Suspense } from "react";

import { MarketingView } from "@/components/marketing/marketing-view";

export const metadata: Metadata = { title: "Marketing Intelligence" };

export default function Page() {
  return (
    <Suspense>
      <MarketingView />
    </Suspense>
  );
}
