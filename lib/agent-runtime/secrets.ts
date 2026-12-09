import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";

/** AES-256-GCM for secrets stored in the database. Stored form: `v1.<iv>.<tag>.<ciphertext>` (base64url). */
const VERSION = "v1";
const IV_BYTES = 12;

/** AGENT_SECRETS_KEY is missing or isn't 32 bytes of base64. */
export class SecretsKeyError extends Error {
  constructor() {
    super("AGENT_SECRETS_KEY must be 32 bytes, base64 encoded.");
  }
}

const decodeKey = (value: string | undefined) => Buffer.from(value ?? "", "base64");

export const hasSecretsKey = (value: string | undefined = process.env.AGENT_SECRETS_KEY) => decodeKey(value).length === 32;

function getKey(): Buffer {
  if (!hasSecretsKey()) throw new SecretsKeyError();
  return decodeKey(process.env.AGENT_SECRETS_KEY);
}

export function encryptSecret(plaintext: string): string {
  const iv = randomBytes(IV_BYTES);
  const cipher = createCipheriv("aes-256-gcm", getKey(), iv);
  const ciphertext = Buffer.concat([cipher.update(plaintext, "utf8"), cipher.final()]);
  return [VERSION, iv.toString("base64url"), cipher.getAuthTag().toString("base64url"), ciphertext.toString("base64url")].join(".");
}

export function decryptSecret(stored: string): string {
  const [version, iv, tag, ciphertext] = stored.split(".");
  if (version !== VERSION || !iv || !tag || ciphertext === undefined) throw new Error("Unrecognized secret format.");
  const decipher = createDecipheriv("aes-256-gcm", getKey(), Buffer.from(iv, "base64url"));
  decipher.setAuthTag(Buffer.from(tag, "base64url"));
  return Buffer.concat([decipher.update(Buffer.from(ciphertext, "base64url")), decipher.final()]).toString("utf8");
}
