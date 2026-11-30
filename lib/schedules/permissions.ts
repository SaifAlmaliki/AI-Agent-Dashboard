import { z } from "zod";


/**
 * What a scheduled run may do without asking, because the user asked for it and confirmed it on the form. By default
 * that's nothing. A run happens with nobody watching while reading web pages and emails that can try to steer it,
 * so the permission is narrow: one named action, and the server sets where it goes.
 */

/** `fixed` holds the arguments the model can't choose, such as the channel. */
export type ScheduleAction = { action: string; fixed: { name: string; value: string }[] };

export type SchedulePermissions = {
  actions: ScheduleAction[];
  /** One sentence on what the run may submit in the browser, such as: Post the summary on my x.com account. */
  browser: string | null;
};

export const NO_PERMISSIONS: SchedulePermissions = { actions: [], browser: null };

export const hasPermissions = (permissions?: SchedulePermissions | null) => !!permissions && (permissions.actions.length > 0 || !!permissions.browser);

export const schedulePermissionsSchema = z.object({
  actions: z
    .array(
      z.object({
        action: z.string().regex(/^[A-Z0-9_]+$/).max(120),
        fixed: z.array(z.object({ name: z.string().max(80), value: z.string().max(500) })).max(10),
      }),
    )
    .max(5),
  browser: z.string().max(300).nullable(),
});

/**
 * The form can only keep, switch off or fill in what the agent offered, and it can't add an action. A new action
 * goes through the agent again, which also checks that the action exists and its app is connected.
 */
export function narrowPermissions(offered: SchedulePermissions, sent: SchedulePermissions): SchedulePermissions | string {
  const actions: ScheduleAction[] = [];
  for (const asked of sent.actions) {
    const allowed = offered.actions.find(({ action }) => action === asked.action);
    if (!allowed) return "That action wasn't part of this schedule. Ask the agent to add it.";
    const fixed = allowed.fixed.map(({ name, value }) => ({ name, value: asked.fixed.find((item) => item.name === name)?.value.trim() ?? value }));
    if (fixed.some(({ value }) => !value)) return "Fill in where each action should go.";
    actions.push({ action: allowed.action, fixed });
  }
  return { actions, browser: offered.browser ? sent.browser?.trim() || null : null };
}

/** Fields a run writes itself each time. Left empty, one of these is something for the run to fill in, not a destination for the user to set. */
const CONTENT_FIELD = /(^|_)(text|body|content|message|subject|title|summary|description|markdown|html|caption|comment|commentary)(_|$)/i;

/** What goes on the form as fixed. Models tend to list every argument, and an empty message body would block Confirm and could never change. */
export function cleanFixedArguments(fixed: { name: string; value: string }[]): { name: string; value: string }[] {
  return fixed
    .slice(0, 10)
    .map(({ name, value }) => ({ name: name.trim().slice(0, 80), value: value.trim().slice(0, 500) }))
    .filter(({ name, value }) => name && (value || !CONTENT_FIELD.test(name)));
}

/** The most sends one run can make, so a run gone wrong can't flood a channel. */
export const MAX_ACTIONS_PER_RUN = 10;

/**
 * Fields that say who or where something goes. Page text could try to add one, such as a bcc, so a value here that the
 * user didn't set is refused. Anything that isn't recognized as one, like a message body, is the model's to write.
 */
const DESTINATION_FIELD =
  /(^|_)(to|cc|bcc|recipients?|emails?|channels?|attendees?|phones?|webhooks?|forward|subreddit|page_id|board|ig_user|author|thing|object|visibility|privacy|targeting)(_|$)|^(channelId|privacyStatus)$/i;

const isEmpty = (value: unknown) => value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0);

export type ActionDecision = { ok: true; input: Record<string, unknown> } | { ok: false; code: string; message: string; next: string };

/**
 * Decides whether a scheduled run may do this. `done` holds what this run already attempted. An outcome can be unknown
 * after a dropped connection, so an identical repeat is refused rather than risk sending the same thing twice.
 */
export function checkScheduledAction(actions: ScheduleAction[], slug: string, input: Record<string, unknown>, done: Set<string>): ActionDecision {
  const allowed = actions.find(({ action }) => action === slug);
  if (!allowed) {
    return { ok: false, code: "needs_approval", message: "The user hasn't confirmed this action for this schedule, and nobody is there to approve it.", next: "Don't try another way to do it. Report exactly what's ready so the user can do it from the chat." };
  }
  if (done.size >= MAX_ACTIONS_PER_RUN) {
    return { ok: false, code: "limit_reached", message: `This run has reached its limit of ${MAX_ACTIONS_PER_RUN} actions.`, next: "Stop here and report what you did and what's left." };
  }
  const fixedNames = new Set(allowed.fixed.map(({ name }) => name));
  const stray = Object.entries(input).find(([key, value]) => !fixedNames.has(key) && DESTINATION_FIELD.test(key) && !isEmpty(value));
  if (stray) {
    return { ok: false, code: "destination_not_confirmed", message: `The user didn't confirm a value for "${stray[0]}" on this schedule, so this was refused.`, next: `Call this again without "${stray[0]}". If it can't work without it, report that the user needs to confirm where this goes.` };
  }
  const merged = { ...input };
  for (const { name, value } of allowed.fixed) merged[name] = Array.isArray(input[name]) ? [value] : value;
  const key = JSON.stringify([slug, merged]);
  if (done.has(key)) {
    return { ok: false, code: "already_attempted", message: "This run already tried exactly this.", next: "Don't repeat it. Report what happened." };
  }
  done.add(key);
  return { ok: true, input: merged };
}

