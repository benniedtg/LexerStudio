import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  output: "standalone", // the Docker image runs .next/standalone/server.js (web/Dockerfile)
  cacheComponents: true,
  partialPrefetching: true,
  // Parse was at /process until 2026-12-28; the query (?batch=, ?document=) goes along.
  redirects: async () => [{ source: "/process", destination: "/parse", permanent: true }],
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
