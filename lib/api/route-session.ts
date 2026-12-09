// Server-only: what every route handler needs first. Import from route handlers.
import { orFailure } from "./client.ts";
import { SIGNED_OUT_MESSAGE } from "./messages.ts";

/**
 * Runs `load` (the request's user and bearer, or null when signed out). Gives what it returned, or the ready JSON
 * `Response`: 401 when signed out, rca-api's status (503 when it can't be reached) with a readable `error` otherwise.
 */
export async function signedInOrFailure<T>(load: () => Promise<T | null>): Promise<T | Response> {
  const loaded = await orFailure(load);
  if (loaded instanceof Response) return loaded;
  return loaded ?? Response.json({ error: SIGNED_OUT_MESSAGE }, { status: 401 });
}
