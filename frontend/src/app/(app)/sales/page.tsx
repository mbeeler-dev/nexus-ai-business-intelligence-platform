import type { Metadata } from "next";
import { Suspense } from "react";

import { SalesView } from "@/components/sales/sales-view";

export const metadata: Metadata = { title: "Sales Intelligence" };

export default function Page() {
  return (
    <Suspense>
      <SalesView />
    </Suspense>
  );
}
