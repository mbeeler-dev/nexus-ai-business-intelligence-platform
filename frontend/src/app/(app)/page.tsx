import { Suspense } from "react";

import { CommandCenter } from "@/components/dashboard/command-center";

export default function Page() {
  return (
    // useSearchParams needs a boundary so the rest of the page can prerender.
    <Suspense>
      <CommandCenter />
    </Suspense>
  );
}
