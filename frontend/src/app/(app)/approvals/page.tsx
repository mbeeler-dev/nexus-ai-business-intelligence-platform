import type { Metadata } from "next";
import { Suspense } from "react";

import { ApprovalsView } from "@/components/approvals/approvals-view";

export const metadata: Metadata = { title: "Approval Center" };

export default function Page() {
  return (
    <Suspense>
      <ApprovalsView />
    </Suspense>
  );
}
