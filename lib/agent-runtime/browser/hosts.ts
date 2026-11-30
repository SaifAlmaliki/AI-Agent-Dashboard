/** Second-level labels that act like a TLD, as in example.co.uk. A heuristic, which avoids a public suffix list. */
const SHARED_SECOND_LEVEL = new Set(["ac", "co", "com", "edu", "gov", "net", "org"]);

function hostToRegistrable(host: string): string {
  const labels = host.toLowerCase().replace(/\.$/, "").split(".");
  const keep = labels.length >= 3 && labels.at(-1)!.length === 2 && SHARED_SECOND_LEVEL.has(labels.at(-2)!) ? 3 : 2;
  return labels.slice(-keep).join(".");
}

/** `https://mail.google.com/x` becomes `google.com`. Logins usually span a site's subdomains. */
export function registrableHost(url: string): string | undefined {
  try {
    const { hostname, protocol } = new URL(url);
    if (protocol !== "http:" && protocol !== "https:" || !hostname) return undefined;
    return hostToRegistrable(hostname);
  } catch {
    return undefined;
  }
}

/** Every site named in some text, written either as a URL or as a bare domain. */
export function hostsMentionedIn(text: string): string[] {
  const matches = text.matchAll(/(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}/gi);
  return [...new Set([...matches].map(([host]) => hostToRegistrable(host)))];
}
