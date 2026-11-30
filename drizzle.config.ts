import { loadEnvConfig } from "@next/env";
import { defineConfig } from "drizzle-kit";

// Load .env / .env.local the same way Next.js does.
loadEnvConfig(process.cwd());

export default defineConfig({
  schema: "./db/schema.ts",
  out: "./drizzle",
  dialect: "postgresql",
  dbCredentials: {
    // DIRECT_URL bypasses the pooler, which is what migrations want.
    url: process.env.DIRECT_URL || process.env.DATABASE_URL!,
  },
  // Only manage `public`; CloudHike Auth owns the `auth` schema.
  schemaFilter: ["public"],
  tablesFilter: ["!pg_stat_monitor*", "!pg_stat_statements*"],
});
