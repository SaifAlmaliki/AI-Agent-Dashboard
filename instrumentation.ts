export async function register() {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  const { configWarnings } = await import("@/lib/startup-check");
  for (const warning of configWarnings()) console.warn(`[config] ${warning}`);
}
