/** A Next.js search param: absent, one value, or one value per repetition. */
export type SearchParam = string | string[] | undefined;

/** The first value of a (possibly repeated) search param. */
export function firstParam(value: SearchParam): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/** A switch in the URL: `?name=1` or `?name=true`. Anything else, or no param, is off. */
export function flagParam(value: SearchParam): boolean {
  const first = firstParam(value);
  return first === "1" || first === "true";
}

/**
 * `path` with the page's search params, after `change` is applied: a string sets that param (replacing every repeat),
 * `undefined` removes it. Params not named in `change` stay as they are, so a filter link doesn't drop the others.
 */
export function searchHref(path: string, params: Record<string, SearchParam>, change: Record<string, string | undefined>): string {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (name in change || value === undefined) continue;
    for (const one of Array.isArray(value) ? value : [value]) search.append(name, one);
  }
  for (const [name, value] of Object.entries(change)) {
    if (value !== undefined) search.set(name, value);
  }
  const query = search.toString();
  return query === "" ? path : `${path}?${query}`;
}
