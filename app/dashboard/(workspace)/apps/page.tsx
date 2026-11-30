import type { Metadata } from "next";
import { AppsDirectory } from "@/components/apps/apps-directory";
import type { AppConnection } from "@/lib/apps/catalog";
import { getAppConnections, getAppsSetupIssue, logAppsFailure } from "@/lib/apps/composio";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Apps" };

const SETUP_MESSAGE = {
  missing_key: "Add a Composio project key as COMPOSIO_API_KEY.",
  consumer_key: "COMPOSIO_API_KEY is a Connect consumer key (ck_), which belongs to one person's accounts. Replace it with a project key (ak_) from the Composio developer dashboard.",
};

export default async function AppsPage() {
  const user = await requireUser();
  const issue = getAppsSetupIssue();

  let connections: AppConnection[] = [];
  let loadFailed = false;
  if (!issue) {
    try {
      connections = await getAppConnections(user.id);
    } catch (err) {
      logAppsFailure("Loading the apps page failed", err);
      loadFailed = true;
    }
  }

  return (
    <AppsDirectory
      initialConnections={connections}
      loadFailed={loadFailed}
      available={!issue}
      // Setup details are for whoever runs the app, so people using it in production don't see them.
      setupHint={issue && process.env.NODE_ENV !== "production" ? SETUP_MESSAGE[issue] : undefined}
    />
  );
}
