import type { NextConfig } from "next";

const api = process.env.NEXUS_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // The badge would cover the account menu.
  devIndicators: false,
  // The browser only ever talks to this origin, so the session cookie stays first-party.
  rewrites: () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  headers: () => [
    {
      source: "/:path*",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "X-Frame-Options", value: "DENY" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      ],
    },
  ],
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" },
    },
  },
};

export default nextConfig;
