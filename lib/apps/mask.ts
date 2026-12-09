// Pure: hides what an error message may quote from a request. No imports, so `node --test` loads it.

const URL_CREDENTIALS = /(?<=\/\/)[^\s/@:]+:[^\s/@]+@/g;
const BEARER = /\b(bearer)\s+\S+/gi;
// Composio keys (ak_, ck_) and OpenRouter-style keys (sk-or-...). A lookbehind rather than \b, so `x_ak_...` is masked too, while `rollback_x` is not.
const API_KEY = /(?<![A-Za-z0-9])(?:(?:ak|ck)_[\w-]+|sk-[\w-]+)/g;
// Any other long run with a digit in it: a token nobody else would have written as a word.
const LONG_TOKEN = /(?<![\w-])(?=[\w-]*\d)[\w-]{32,}(?![\w-])/g;

export function maskSecrets(text: string): string {
  return text
    .replace(URL_CREDENTIALS, "[credentials]@")
    .replace(BEARER, "$1 [token]")
    .replace(API_KEY, "[key]")
    .replace(LONG_TOKEN, "[token]");
}
