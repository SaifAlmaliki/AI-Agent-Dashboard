// Server-only: signs the short-lived tokens that rca-api (services/rca-service) accepts. Never import from a client component.
import { createHmac } from "node:crypto";

const MIN_SECRET_LENGTH = 32;
const TOKEN_LIFETIME_SECONDS = 60;

function base64url(input: string | Buffer) {
  return Buffer.from(input).toString("base64url");
}

/**
 * HS256 JWT for rca-api: `sub`, `name`, `role`, `iat`, `exp` (+60 s), `iss "blyzk"`, `aud "rca-api"`.
 * Key order and compact JSON matter, since the shared test vector compares the token byte for byte.
 */
export function mintRcaToken(
  user: { id: string; name: string; role: string },
  now: number = Date.now(),
  secret: string | undefined = process.env.RCA_SHARED_SECRET,
): string {
  if (!secret || secret.length < MIN_SECRET_LENGTH) {
    throw new Error(`RCA_SHARED_SECRET must be set to at least ${MIN_SECRET_LENGTH} characters.`);
  }
  const iat = Math.floor(now / 1000);
  const header = base64url(JSON.stringify({ alg: "HS256", typ: "JWT" }));
  const payload = base64url(
    JSON.stringify({
      sub: user.id,
      name: user.name,
      role: user.role,
      iat,
      exp: iat + TOKEN_LIFETIME_SECONDS,
      iss: "blyzk",
      aud: "rca-api",
    }),
  );
  const signature = createHmac("sha256", secret).update(`${header}.${payload}`).digest("base64url");
  return `${header}.${payload}.${signature}`;
}
