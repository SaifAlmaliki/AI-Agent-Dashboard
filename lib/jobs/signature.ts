import { createHmac, timingSafeEqual } from "node:crypto";

/** The header rca-jobs signs its calls with: `t=<unix seconds>,v1=<hex HMAC-SHA256 of "<t>.<raw body>">`. */
export const SIGNATURE_HEADER = "x-blyzk-signature";

/** A signature further from now than this is refused, so a captured request can't be replayed later. */
const MAX_SKEW_SECONDS = 300;
/** The same floor rca-api puts on JOBS_SIGNING_SECRET, so the REPLACE_ME placeholder never verifies anything. */
const MIN_SECRET_LENGTH = 32;

/** Checks that a request came from rca-jobs (or rca-api's kick): a recent `t`, and the HMAC of the exact bytes received. */
export function verifyJobSignature(rawBody: string, header: string | null, secret: string | undefined, now = Date.now()): boolean {
  if (!secret || secret.length < MIN_SECRET_LENGTH || !header) return false;
  const parts = new Map(
    header.split(",").map((part) => {
      const at = part.indexOf("=");
      return (at < 0 ? [part, ""] : [part.slice(0, at), part.slice(at + 1)]) as [string, string];
    }),
  );
  const issuedAt = parts.get("t");
  const received = parts.get("v1");
  if (!issuedAt || !received || !/^\d+$/.test(issuedAt)) return false;
  if (Math.abs(now / 1000 - Number(issuedAt)) > MAX_SKEW_SECONDS) return false;

  const expected = Buffer.from(createHmac("sha256", secret).update(`${issuedAt}.${rawBody}`).digest("hex"));
  const actual = Buffer.from(received);
  return expected.length === actual.length && timingSafeEqual(expected, actual);
}
