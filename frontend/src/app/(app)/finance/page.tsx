import type { Metadata } from "next";
import { Suspense } from "react";

import { FinanceView } from "@/components/finance/finance-view";

export const metadata: Metadata = { title: "Financial Intelligence" };

export default function Page() {
  return (
    <Suspense>
      <FinanceView />
    </Suspense>
  );
}
