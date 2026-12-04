/** Chat attachments the agent can read. Shared by the composer and the server. Bytes are not stored. */

export const CHAT_FILE_ACCEPT = ".pdf,.txt,.md,.markdown,.csv";
export const MAX_CHAT_FILES = 5;
/** Raw bytes, before base64. Keeps the JSON body under the 4.5 MB request limit. */
export const MAX_CHAT_FILE_BYTES = 2 * 1024 * 1024;
export const MAX_CHAT_FILES_BYTES = Math.floor(2.5 * 1024 * 1024);
export const MAX_CHAT_TEXT_CHARS = 100_000;

const TEXT_EXTENSIONS = new Set(["txt", "md", "markdown", "csv"]);

export type PreparedAttachment =
  | { kind: "pdf"; name: string; dataUrl: string }
  | { kind: "text"; name: string; text: string };

export type IncomingChatFile = { name: string; data: string };

/** The file's own name, without a directory. */
export function chatFileName(name: string): string {
  const base = name.replace(/\\/g, "/").split("/").pop()?.replace(/[\r\n\0]/g, "").trim() ?? "";
  return base.slice(0, 255);
}

export function chatFileExtension(name: string): string {
  const base = chatFileName(name);
  const dot = base.lastIndexOf(".");
  if (dot <= 0) return "";
  return base.slice(dot + 1).toLowerCase();
}

/** Why this file can't be attached, or null when it can. `pendingBytes` is the size of files already chosen. */
export function chatFileProblem(name: string, bytes: number, pendingCount: number, pendingBytes: number): string | null {
  const label = chatFileName(name) || "This file";
  if (pendingCount >= MAX_CHAT_FILES) return `You can attach up to ${MAX_CHAT_FILES} files.`;
  const extension = chatFileExtension(name);
  if (extension !== "pdf" && !TEXT_EXTENSIONS.has(extension)) return "Attach a PDF or a plain text file (.txt, .md, .csv).";
  if (bytes <= 0) return `${label} is empty.`;
  if (bytes > MAX_CHAT_FILE_BYTES) return `${label} is over 2 MB.`;
  if (pendingBytes + bytes > MAX_CHAT_FILES_BYTES) return "Attached files together have to be under 2.5 MB.";
  return null;
}

function decodeBase64(data: string): Uint8Array | null {
  const cleaned = data.replace(/\s/g, "");
  if (!cleaned || cleaned.length % 4 === 1 || !/^[A-Za-z0-9+/]*={0,2}$/.test(cleaned)) return null;
  try {
    const binary = atob(cleaned);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
    return bytes;
  } catch {
    return null;
  }
}

function toBase64(bytes: Uint8Array): string {
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

/** Checks the upload and turns it into what the model can read. File bytes never go in the database. */
export function prepareChatFiles(incoming: IncomingChatFile[]): { ok: true; files: PreparedAttachment[] } | { ok: false; error: string } {
  if (incoming.length > MAX_CHAT_FILES) return { ok: false, error: `You can attach up to ${MAX_CHAT_FILES} files.` };
  const files: PreparedAttachment[] = [];
  let total = 0;
  for (const item of incoming) {
    const name = chatFileName(item.name);
    if (!name || name === "." || name === "..") return { ok: false, error: "That file needs a name." };
    const bytes = decodeBase64(item.data);
    if (!bytes) return { ok: false, error: `${name} couldn't be read.` };
    const problem = chatFileProblem(name, bytes.length, files.length, total);
    if (problem) return { ok: false, error: problem };
    total += bytes.length;
    const extension = chatFileExtension(name);
    if (extension === "pdf") {
      const header = String.fromCharCode(...bytes.subarray(0, 5));
      if (header !== "%PDF-") return { ok: false, error: `${name} isn't a PDF.` };
      files.push({ kind: "pdf", name, dataUrl: `data:application/pdf;base64,${toBase64(bytes)}` });
      continue;
    }
    let text: string;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
    } catch {
      return { ok: false, error: `${name} isn't valid UTF-8 text.` };
    }
    if (text.includes("\u0000")) return { ok: false, error: `${name} isn't a plain text file.` };
    text = text.replace(/^\uFEFF/, "");
    if (!text.trim()) return { ok: false, error: `${name} is empty.` };
    if (text.length > MAX_CHAT_TEXT_CHARS) return { ok: false, error: `${name} is too long to read here.` };
    files.push({ kind: "text", name, text });
  }
  return { ok: true, files };
}

/** The user turn as the model should see it. PDFs stay separate so they can be sent as files. */
export function userModelParts(message: { content: string; attachments?: string[]; files?: PreparedAttachment[] }): {
  text: string;
  pdfs: { name: string; dataUrl: string }[];
} {
  const files = message.files ?? [];
  const pdfs = files.flatMap((file) => (file.kind === "pdf" ? [{ name: file.name, dataUrl: file.dataUrl }] : []));
  const texts = files.flatMap((file) => (file.kind === "text" ? [`[Attached file: ${file.name}]\n${file.text}`] : []));
  const note =
    files.length === 0 && message.attachments?.length
      ? `[The user attached: ${message.attachments.join(", ")}. The file contents are not in this message. Ask them to attach the file again if you still need the file.]`
      : "";
  const written = message.content.trim();
  const text = [written || (files.length ? "Please read the attached file." : ""), ...texts, note].filter(Boolean).join("\n\n");
  return { text, pdfs };
}
