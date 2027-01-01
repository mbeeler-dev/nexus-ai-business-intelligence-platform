import "@fontsource-variable/instrument-sans";
import type { Metadata } from "next";
import { headers } from "next/headers";

import { Providers } from "@/components/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "NEXUS AI", template: "%s · NEXUS AI" },
  description: "Business intelligence computed from your own data, with every number explained.",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Reading it also makes every page render per request, which the code in it needs.
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    // next-themes sets the class before hydration, which React would otherwise report.
    <html lang="en" className="antialiased" suppressHydrationWarning>
      <body>
        <Providers nonce={nonce}>{children}</Providers>
      </body>
    </html>
  );
}
