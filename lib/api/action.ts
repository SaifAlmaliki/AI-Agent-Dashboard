// Server-only: the guard a Server Action's body runs in. Import from "use server" files.
import { tryApi } from "./client.ts";

/**
 * Runs a Server Action's body. When rca-api can't answer (the session check in `requireApiAuth` included) the action gets
 * `failed(message)`, the readable text, instead of throwing to the error boundary. Redirects and `notFound()` pass through.
 */
export async function guardAction<T>(run: () => Promise<T>, failed: (message: string) => T): Promise<T> {
  const result = await tryApi(run);
  return result.ok ? result.value : failed(result.message);
}
