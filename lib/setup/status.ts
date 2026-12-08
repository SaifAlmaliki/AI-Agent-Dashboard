/** The values the app can't start without. */
const CORE_KEYS = ["RCA_API_URL"] as const;

/** True once rca-api is configured, so the app itself can run. */
export function isAppConfigured() {
  return CORE_KEYS.every((key) => Boolean(process.env[key]));
}
