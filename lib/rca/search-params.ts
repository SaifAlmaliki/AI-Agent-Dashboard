/** A Next.js search param: absent, one value, or one value per repetition. */
export type SearchParam = string | string[] | undefined;

/** The first value of a (possibly repeated) search param. */
export function firstParam(value: SearchParam): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}
