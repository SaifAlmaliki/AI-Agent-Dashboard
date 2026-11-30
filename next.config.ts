import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // Loads provider SDKs and browser-driver packages at runtime, which bundling breaks.
  serverExternalPackages: ["@browserbasehq/stagehand"],
};

export default nextConfig;
