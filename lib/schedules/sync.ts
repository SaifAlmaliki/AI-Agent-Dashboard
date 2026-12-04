import { getJobTimeoutSeconds } from "@/lib/agent-runtime/limits";
import { areJobsAvailable, createJobSchedule, deleteJobSchedule, setJobScheduleEnabled } from "@/lib/jobs";
import { cronsFor, type ScheduleRule } from "@/lib/schedules/rule";

export type JobScheduleSpec = {
  /** Keeps a schedule's minutes spread out, and stays the same across edits. */
  seed: string;
  name: string;
  rule: ScheduleRule;
  timezone: string;
  path: string;
  body: unknown;
  enabled: boolean;
};

const statusOf = (err: unknown) => (err as { status?: unknown })?.status;

/** Deletes these schedules, as far as it can. A leftover one finds nothing to do when it fires, because the app's own row decides. Failures are logged, and the return value is how many there were. */
export async function deleteJobSchedules(ids: string[]): Promise<number> {
  const results = await Promise.all(
    ids.map((id) =>
      deleteJobSchedule(id).then(
        () => 0,
        (err) => {
          console.error("Couldn't delete a schedule in Jobs", { status: statusOf(err) });
          return 1;
        },
      ),
    ),
  );
  return results.reduce<number>((total, failed) => total + failed, 0);
}

/**
 * Creates the schedules for a rule and returns their ids. It's all or nothing, and the old ones go only after the new
 * ones exist, so a refusal leaves things as they were. Without Jobs (localhost) there's nothing to create.
 */
export async function replaceJobSchedules(spec: JobScheduleSpec, current: string[]): Promise<string[]> {
  if (!areJobsAvailable()) return [];
  const created: string[] = [];
  try {
    for (const cron of cronsFor(spec.rule, spec.seed)) {
      const schedule = await createJobSchedule({ name: spec.name, cron, timezone: spec.timezone, path: spec.path, body: spec.body, timeoutSeconds: getJobTimeoutSeconds(), enabled: spec.enabled });
      created.push(schedule.id);
    }
  } catch (err) {
    await deleteJobSchedules(created);
    throw err;
  }
  await deleteJobSchedules(current);
  return created;
}

/**
 * Pauses or resumes. Pausing can't really fail, because every run first checks the app's own row and skips a paused
 * one, so that failure is only logged. Resuming can, so that throws. If a schedule has gone from Jobs, it's made again.
 */
export async function switchJobSchedules(spec: JobScheduleSpec, current: string[]): Promise<string[]> {
  if (!areJobsAvailable()) return current;
  if (spec.enabled && current.length === 0) return replaceJobSchedules(spec, []);
  try {
    await Promise.all(current.map((id) => setJobScheduleEnabled(id, spec.enabled)));
    return current;
  } catch (err) {
    if (!spec.enabled) {
      console.error("Couldn't pause a schedule in Jobs", { status: statusOf(err) });
      return current;
    }
    if (statusOf(err) === 404) return replaceJobSchedules(spec, current);
    throw err;
  }
}
