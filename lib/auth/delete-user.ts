import { forgetBrowser } from "@/lib/agent-runtime/browser/cleanup";
import { disconnectAllApps, logAppsFailure } from "@/lib/apps/composio";
import { expectOk, type ApiAuth } from "@/lib/api/client";
import { deleteUserRow, disableUser } from "@/lib/api/users";

const BROWSER_WARNING = "Couldn't remove a cloud browser login.";
const APPS_WARNING = "Couldn't remove their connected apps.";

/**
 * Deletes a user in two steps: rca-api disables the account (so it can't create new outside resources) and lists
 * their cloud browser logins, then the logins and connected apps are removed here, then rca-api deletes the account
 * and everything it owns. The outside cleanup is best effort: a failure is logged and returned as a warning, and
 * the account is deleted regardless. A refusal from rca-api (your own account, the last admin) throws an `ApiError`.
 */
export async function deleteUser(auth: ApiAuth, userId: string): Promise<{ warnings: string[] }> {
  const warnings = new Set<string>();
  const { browsers } = expectOk(await disableUser(auth, userId, "delete"));

  for (const browser of browsers) {
    try {
      if (!(await forgetBrowser(browser))) warnings.add(BROWSER_WARNING);
    } catch (err) {
      console.error("Couldn't remove a cloud browser login while deleting a user", {
        name: err instanceof Error ? err.name : typeof err,
      });
      warnings.add(BROWSER_WARNING);
    }
  }

  try {
    await disconnectAllApps(userId);
  } catch (err) {
    logAppsFailure("Couldn't remove a user's connected apps", err);
    warnings.add(APPS_WARNING);
  }

  expectOk(await deleteUserRow(auth, userId));
  return { warnings: [...warnings] };
}
