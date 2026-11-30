import { lookup as dnsLookupCallback } from "node:dns";
import { lookup } from "node:dns/promises";
import { BlockList, isIP, type LookupFunction } from "node:net";
import { Agent, fetch as undiciFetch } from "undici";

/**
 * Base URLs come from users and the server calls them, so they must not be able to reach internal
 * services. Outside production anything goes, which keeps local models (Ollama, LM Studio) usable.
 */
const allowInternal = () => process.env.NODE_ENV !== "production";

/** A problem with a base URL. The message is safe to show to the user. */
export class EndpointError extends Error {}

const blocked = new BlockList();
for (const [network, prefix] of [
  ["0.0.0.0", 8],
  ["10.0.0.0", 8],
  ["100.64.0.0", 10],
  ["127.0.0.0", 8],
  ["169.254.0.0", 16],
  ["172.16.0.0", 12],
  ["192.0.0.0", 24],
  ["192.168.0.0", 16],
  ["198.18.0.0", 15],
  ["224.0.0.0", 4],
  ["240.0.0.0", 4],
] as const) {
  blocked.addSubnet(network, prefix, "ipv4");
}
for (const [network, prefix] of [
  ["::", 128],
  ["::1", 128],
  ["64:ff9b::", 96],
  ["2002::", 16],
  ["fc00::", 7],
  ["fe80::", 10],
  ["ff00::", 8],
] as const) {
  blocked.addSubnet(network, prefix, "ipv6");
}

/** Checks the URL's shape and returns it without a trailing slash. Throws EndpointError. */
export function normalizeBaseUrl(raw: string): string {
  let url: URL;
  try {
    url = new URL(raw.trim());
  } catch {
    throw new EndpointError("Enter a full base URL, like https://api.example.com/v1.");
  }
  if (url.username || url.password || url.search || url.hash) {
    throw new EndpointError("The base URL can't include a username, password, query or fragment.");
  }
  const allowed = url.protocol === "https:" || (url.protocol === "http:" && allowInternal());
  if (!allowed) throw new EndpointError("The base URL must start with https://.");
  return url.href.replace(/\/+$/, "");
}

/** assertPublicHost, except that outside production a user's own endpoint may be internal. */
export async function assertPublicEndpoint(rawUrl: string): Promise<void> {
  if (!allowInternal()) await assertPublicHost(rawUrl);
}

/** Rejects hosts that resolve to private, loopback or link-local addresses, in every environment. Throws EndpointError. */
export async function assertPublicHost(rawUrl: string): Promise<void> {
  const host = new URL(rawUrl).hostname.replace(/^\[|\]$/g, "");

  let addresses: { address: string; family: number }[];
  try {
    const family = isIP(host);
    addresses = family ? [{ address: host, family }] : await lookup(host, { all: true });
  } catch {
    throw new EndpointError("We couldn't find that base URL's host.");
  }
  for (const { address, family } of addresses) {
    if (blocked.check(address, family === 6 ? "ipv6" : "ipv4")) {
      throw new EndpointError("The base URL must be a public address.");
    }
  }
}

const isBlockedAddress = (address: string, family: number) => blocked.check(address, family === 6 ? "ipv6" : "ipv4");

/**
 * Checks the addresses a socket is about to connect to. A separate check before the request isn't
 * enough, because a hostile DNS server can answer differently the second time (DNS rebinding).
 */
const publicOnlyLookup: LookupFunction = (hostname, options, callback) => {
  dnsLookupCallback(hostname, { ...options, all: true }, (err, addresses) => {
    if (err) return callback(err, "", 0);
    const bad = addresses.find(({ address, family }) => isBlockedAddress(address, family));
    if (bad) return callback(new EndpointError("That address is not public."), "", 0);
    if (options.all) return callback(null, addresses);
    callback(null, addresses[0].address, addresses[0].family);
  });
};

const publicOnlyDispatcher = new Agent({ connect: { lookup: publicOnlyLookup } });

/** A fetch that can only connect to public addresses. IP-literal URLs skip DNS, so assertPublicHost covers those. */
export const publicOnlyFetch: typeof fetch = async (input, init) => {
  const url = input instanceof Request ? input.url : input.toString();
  await assertPublicHost(url);
  const options = { ...init, dispatcher: publicOnlyDispatcher };
  return undiciFetch(url, options as Parameters<typeof undiciFetch>[1]) as unknown as Response;
};

/** A fetch for user-configured endpoints, which never follows redirects. */
export const guardedFetch: typeof fetch = async (input, init) => {
  const options = { ...init, redirect: "error" as const };
  return allowInternal() ? fetch(input, options) : publicOnlyFetch(input, options);
};
