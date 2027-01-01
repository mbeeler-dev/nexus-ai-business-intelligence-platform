import type { Metadata } from "next";
import { Suspense } from "react";

import { ObservatoryView } from "@/components/observatory/observatory-view";

export const metadata: Metadata = { title: "AI Observatory" };

export default function Page() {
  return (
    <Suspense>
      <ObservatoryView />
    </Suspense>
  );
}
