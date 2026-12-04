/**
 * Limits for one agent run. A turn is one model call, and most browser steps take one turn, so
 * `browserSteps` sits below `maxTurns`. The tools run out first and leave the model turns to write its answer.
 */
export type RunMode = "chat" | "background";

export type RunLimits = {
  maxTurns: number;
  searches: number;
  pages: number;
  browserSteps: number;
  /** Lookups and actions in connected apps. */
  appCalls: number;
  /** How long the run may use tools. The model then answers with what it has. */
  workSeconds: number;
  /** Browserbase ends the session on its own after this, even if our server dies. */
  browserSessionSeconds: number;
};

/** What the job waits for. CloudHike Jobs allows 300 seconds unless JOBS_TIMEOUT_SECONDS is set, capped at 1800 because that is the longest a function on this host (maxDuration in the jobs routes) may run. */
export function getJobTimeoutSeconds(): number {
  const configured = Number(process.env.JOBS_TIMEOUT_SECONDS);
  return Number.isInteger(configured) && configured >= 120 ? Math.min(configured, 1800) : 300;
}

export function getRunLimits(mode: RunMode): RunLimits {
  if (mode === "chat") {
    return { maxTurns: 40, searches: 5, pages: 10, browserSteps: 30, appCalls: 30, workSeconds: 480, browserSessionSeconds: 600 };
  }
  const jobSeconds = getJobTimeoutSeconds();
  return {
    maxTurns: 150,
    searches: 20,
    pages: 50,
    browserSteps: 120,
    appCalls: 100,
    // Leaves time to write the answer and save it before the job gives up on us.
    workSeconds: jobSeconds - 60,
    browserSessionSeconds: jobSeconds,
  };
}
