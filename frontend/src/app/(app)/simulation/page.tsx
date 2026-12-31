import type { Metadata } from "next";
import { Suspense } from "react";

import { SimulationView } from "@/components/simulation/simulation-view";

export const metadata: Metadata = { title: "Simulation Lab" };

export default function Page() {
  return (
    <Suspense>
      <SimulationView />
    </Suspense>
  );
}
