import assert from "node:assert/strict";
import { test } from "node:test";
import { chatFileProblem, prepareChatFiles, userModelParts } from "./chat-files.ts";

const b64 = (bytes: Buffer | string) => Buffer.from(bytes).toString("base64");

test("chatFileProblem accepts a pdf and refuses other types and sizes", () => {
  assert.equal(chatFileProblem("arabic_resume_1.pdf", 100, 0, 0), null);
  assert.equal(chatFileProblem("notes.md", 100, 0, 0), null);
  assert.equal(chatFileProblem("John Doe.docx", 100, 0, 0), "Attach a PDF or a plain text file (.txt, .md, .csv).");
  assert.match(chatFileProblem("big.pdf", 3 * 1024 * 1024, 0, 0) ?? "", /over 2 MB/);
  assert.match(chatFileProblem("b.pdf", 1024, 5, 0) ?? "", /up to 5/);
});

test("prepareChatFiles reads a pdf and utf-8 text, and rejects a fake pdf", () => {
  const pdf = prepareChatFiles([{ name: "resume.pdf", data: b64("%PDF-1.7\n") }]);
  assert.equal(pdf.ok, true);
  if (!pdf.ok) return;
  assert.equal(pdf.files[0].kind, "pdf");
  if (pdf.files[0].kind !== "pdf") return;
  assert.match(pdf.files[0].dataUrl, /^data:application\/pdf;base64,/);

  const text = prepareChatFiles([{ name: "notes.txt", data: b64("ملخص\nhello") }]);
  assert.equal(text.ok, true);
  if (!text.ok) return;
  assert.deepEqual(text.files[0], { kind: "text", name: "notes.txt", text: "ملخص\nhello" });

  const fake = prepareChatFiles([{ name: "resume.pdf", data: b64("not a pdf") }]);
  assert.deepEqual(fake, { ok: false, error: "resume.pdf isn't a PDF." });
});

test("prepareChatFiles drops a directory from the name and refuses binary text", () => {
  const named = prepareChatFiles([{ name: "C:\\docs\\sheet.csv", data: b64("a,b\n1,2\n") }]);
  assert.equal(named.ok, true);
  if (!named.ok || named.files[0].kind !== "text") return;
  assert.equal(named.files[0].name, "sheet.csv");
  assert.equal(named.files[0].text, "a,b\n1,2\n");

  const binary = prepareChatFiles([{ name: "data.csv", data: b64(Buffer.from([0x61, 0x00, 0x62])) }]);
  assert.equal(binary.ok, false);
});

test("userModelParts gives the model the file on this turn and only the name afterwards", () => {
  const prepared = prepareChatFiles([
    { name: "resume.pdf", data: b64("%PDF-1.4\n") },
    { name: "bio.md", data: b64("# Ada") },
  ]);
  assert.equal(prepared.ok, true);
  if (!prepared.ok) return;
  const current = userModelParts({ content: "summarize", files: prepared.files });
  assert.match(current.text, /summarize/);
  assert.match(current.text, /\[Attached file: bio.md\]\n# Ada/);
  assert.equal(current.pdfs.length, 1);
  assert.equal(current.pdfs[0].name, "resume.pdf");
  assert.doesNotMatch(current.text, /not in this message/);

  const later = userModelParts({ content: "what was their email?", attachments: ["resume.pdf"] });
  assert.match(later.text, /not in this message/);
  assert.equal(later.pdfs.length, 0);
});
