import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // A self-contained server for the `web` image (Dockerfile.web): .next/standalone/server.js.
  output: "standalone",
  // Loads provider SDKs and browser-driver packages at runtime, which bundling breaks.
  serverExternalPackages: ["@browserbasehq/stagehand"],
  async redirects() {
    return [{ source: "/dashboard/settings/plan", destination: "/dashboard/settings/usage", permanent: true }];
  },
};

export default nextConfig;
