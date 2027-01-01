import type { NextConfig } from "next";

const api = process.env.NEXUS_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // The Docker image only needs the files the server uses. `next start` needs the normal build.
  output: process.env.STANDALONE ? "standalone" : undefined,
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
        { key: "Permissions-Policy", value: "camera=(), geolocation=(), microphone=()" },
        // Browsers only follow this when the page came over HTTPS.
        { key: "Strict-Transport-Security", value: "max-age=31536000" },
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
