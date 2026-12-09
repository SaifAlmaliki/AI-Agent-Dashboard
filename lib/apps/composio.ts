import { Composio } from "@composio/core";
import { APP_SLUGS, type AppConnection, type AppConnectionStatus } from "@/lib/apps/catalog";
import { maskSecrets } from "@/lib/apps/mask";

/** A failure whose message is written for the end user. Composio's own error text never reaches them. */
export class AppsError extends Error {}

export type AppsSetupIssue = "missing_key" | "consumer_key";

/**
 * `ck_` keys belong to one person's Composio Connect account. If this app accepted one, every user would
 * act through the same person's Gmail and Slack, so it counts as not set up rather than as a working key.
 */
export function getAppsSetupIssue(): AppsSetupIssue | null {
  const key = process.env.COMPOSIO_API_KEY;
  if (!key) return "missing_key";
  if (key.startsWith("ck_")) return "consumer_key";
  return null;
}

export const areAppsAvailable = () => getAppsSetupIssue() === null;

let client: Composio | undefined;

export function getComposio(): Composio {
  if (!areAppsAvailable()) throw new AppsError("App connections aren't set up yet.");
  client ??= new Composio({ apiKey: process.env.COMPOSIO_API_KEY, allowTracking: false });
  return client;
}

export function logAppsFailure(what: string, err: unknown) {
  // The message says what went wrong; Composio errors can quote a key or a header, so secrets are masked and the text is cut.
  const message = err instanceof Error ? maskSecrets(err.message).slice(0, 300) : undefined;
  console.error(what, { name: err instanceof Error ? err.name : typeof err, status: (err as { status?: unknown })?.status, message });
}

export function appReturnUrl(): string {
  const appUrl = (process.env.NEXT_PUBLIC_APP_URL || "http://localhost:3000").replace(/\/$/, "");
  return `${appUrl}/dashboard/apps/connected`;
}

type Account = { id: string; status: string; createdAt: string; isDisabled: boolean; toolkit: { slug: string } };

const MAX_PAGES = 5;

async function listAccounts(userId: string, slugs: string[]): Promise<Account[]> {
  const composio = getComposio();
  const accounts: Account[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < MAX_PAGES; page++) {
    const result = await composio.connectedAccounts.list({ userIds: [userId], toolkitSlugs: slugs, limit: 100, cursor });
    accounts.push(...result.items);
    cursor = result.nextCursor ?? undefined;
    if (!cursor) break;
  }
  return accounts.filter((account) => slugs.includes(account.toolkit.slug) && !account.isDisabled);
}

function toConnection(slug: string, accounts: Account[]): AppConnection {
  const mine = accounts.filter((account) => account.toolkit.slug === slug);
  const active = mine.find((account) => account.status === "ACTIVE");
  const status: AppConnectionStatus = active
    ? "connected"
    : mine.some((account) => account.status === "EXPIRED")
      ? "expired"
      : "not_connected";
  return { slug, status, connectedAt: active?.createdAt ?? null };
}

/** Composio holds the connections, so what it says now is always the answer and nothing is stored here. */
export async function getAppConnections(userId: string): Promise<AppConnection[]> {
  const accounts = await listAccounts(userId, APP_SLUGS);
  return APP_SLUGS.map((slug) => toConnection(slug, accounts));
}

export async function getAppConnection(userId: string, slug: string): Promise<AppConnection> {
  return toConnection(slug, await listAccounts(userId, [slug]));
}

/** Returns the page where the user signs in to the app. It sends them back to our return page. */
export async function startAppConnection(userId: string, slug: string): Promise<string> {
  const callbackUrl = appReturnUrl();
  const session = await getComposio().create(userId, { toolkits: { enable: [slug] }, manageConnections: { callbackUrl } });
  const request = await session.authorize(slug, { callbackUrl });
  const url = request.redirectUrl;
  if (!url || !url.startsWith("https://")) throw new AppsError("That app's sign-in page isn't available right now.");
  return url;
}

/** Removes all of this user's accounts for the app, including expired ones. */
export async function disconnectApp(userId: string, slug: string): Promise<void> {
  const composio = getComposio();
  const accounts = await listAccounts(userId, [slug]);
  await Promise.all(accounts.map((account) => composio.connectedAccounts.delete(account.id)));
}

/** Removes every account this user has with Composio, expired and disabled ones included. Errors propagate. */
export async function disconnectAllApps(userId: string): Promise<void> {
  if (!areAppsAvailable()) return;
  const composio = getComposio();
  const ids: string[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < MAX_PAGES; page++) {
    const result = await composio.connectedAccounts.list({ userIds: [userId], limit: 100, cursor });
    ids.push(...result.items.map((account) => account.id));
    cursor = result.nextCursor ?? undefined;
    if (!cursor) break;
  }
  await Promise.all(ids.map((id) => composio.connectedAccounts.delete(id)));
}
