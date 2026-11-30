import type { Usage } from "@openai/agents";

/** What a model call was for. */
export type UsageKind = "agent" | "browser" | "web_search";
/** What started the run. */
export type UsageSource = "chat" | "task" | "widget" | "schedule";

export type UsageEntry = {
  kind: UsageKind;
  model: string;
  requests: number;
  inputTokens: number;
  outputTokens: number;
  cachedTokens: number;
  reasoningTokens: number;
};

export type UsageMeter = {
  add: (entry: UsageEntry) => void;
  /** Adds an Agents SDK run's usage. */
  addRun: (usage: Usage | undefined, meta: Pick<UsageEntry, "kind" | "model">) => void;
  /** Totals so far, one per kind and model. */
  entries: () => UsageEntry[];
};

const toCount = (value: unknown) => (typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.round(value) : 0);

/** Sums one key across the SDK's token details, which come as a list of objects and may be nested. */
function sumDetail(details: unknown, keys: string[]): number {
  if (!details) return 0;
  const list = Array.isArray(details) ? details : [details];
  return list.reduce<number>((total, item) => {
    if (!item || typeof item !== "object") return total;
    const record = item as Record<string, unknown>;
    return total + keys.reduce((sum, key) => sum + toCount(record[key]), 0);
  }, 0);
}

/** Collects the tokens one agent run uses, from every model it calls, so they can be saved as the run ends. */
export function createUsageMeter(): UsageMeter {
  const totals = new Map<string, UsageEntry>();

  function add(entry: UsageEntry) {
    if (entry.requests + entry.inputTokens + entry.outputTokens === 0) return;
    const key = `${entry.kind}|${entry.model}`;
    const current = totals.get(key);
    if (!current) {
      totals.set(key, { ...entry });
      return;
    }
    current.requests += entry.requests;
    current.inputTokens += entry.inputTokens;
    current.outputTokens += entry.outputTokens;
    current.cachedTokens += entry.cachedTokens;
    current.reasoningTokens += entry.reasoningTokens;
  }

  return {
    add,
    addRun(usage, meta) {
      if (!usage) return;
      add({
        ...meta,
        requests: toCount(usage.requests),
        inputTokens: toCount(usage.inputTokens),
        outputTokens: toCount(usage.outputTokens),
        cachedTokens: sumDetail(usage.inputTokensDetails, ["cached_tokens", "cachedTokens"]),
        reasoningTokens: sumDetail(usage.outputTokensDetails, ["reasoning_tokens", "reasoningTokens"]),
      });
    },
    entries: () => [...totals.values()],
  };
}

export { toCount as usageCount };
