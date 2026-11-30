import { tool } from "@openai/agents";
import { z } from "zod";

const MAX_LENGTH = 500;
const MAX_DEPTH = 50;

const CONSTANTS: Record<string, number> = { pi: Math.PI, e: Math.E };

const FUNCTIONS: Record<string, (...args: number[]) => number> = {
  abs: Math.abs,
  sqrt: Math.sqrt,
  cbrt: Math.cbrt,
  round: Math.round,
  floor: Math.floor,
  ceil: Math.ceil,
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  log: Math.log10,
  ln: Math.log,
  exp: Math.exp,
  pow: Math.pow,
  min: Math.min,
  max: Math.max,
};

/**
 * Evaluates arithmetic with a small parser, so the model's input never reaches eval or new Function.
 * Precedence, lowest first: + - then * / % then unary minus then ^ (right-associative), so -2^2 is -4.
 * Throws an Error whose message is safe to return to the model.
 */
export function evaluateExpression(expression: string): number {
  const source = expression.replace(/\s+/g, "");
  if (!source) throw new Error("The expression is empty.");
  if (source.length > MAX_LENGTH) throw new Error(`The expression is longer than ${MAX_LENGTH} characters.`);

  let pos = 0;
  let depth = 0;

  const peek = () => source[pos];
  const accept = (char: string) => (peek() === char ? (pos++, true) : false);

  function nested<T>(parse: () => T): T {
    if (++depth > MAX_DEPTH) throw new Error("The expression is nested too deeply.");
    const value = parse();
    depth--;
    return value;
  }

  function parseSum(): number {
    let value = parseProduct();
    while (peek() === "+" || peek() === "-") {
      value = source[pos++] === "+" ? value + parseProduct() : value - parseProduct();
    }
    return value;
  }

  function parseProduct(): number {
    let value = parseUnary();
    while (peek() === "*" || peek() === "/" || peek() === "%") {
      const op = source[pos++];
      const right = parseUnary();
      if (op !== "*" && right === 0) throw new Error("Division by zero.");
      value = op === "*" ? value * right : op === "/" ? value / right : value % right;
    }
    return value;
  }

  function parseUnary(): number {
    if (accept("-")) return nested(() => -parseUnary());
    if (accept("+")) return nested(parseUnary);
    return parsePower();
  }

  function parsePower(): number {
    const base = parseAtom();
    // The exponent goes back through parseUnary, which allows 2^-1 and makes ^ right-associative.
    return accept("^") ? Math.pow(base, nested(parseUnary)) : base;
  }

  function parseAtom(): number {
    if (accept("(")) {
      const value = nested(parseSum);
      if (!accept(")")) throw new Error("Missing closing parenthesis.");
      return value;
    }

    const number = /^(\d+\.?\d*|\.\d+)(e[+-]?\d+)?/i.exec(source.slice(pos));
    if (number) {
      pos += number[0].length;
      return Number(number[0]);
    }

    const name = /^[a-z]+/i.exec(source.slice(pos))?.[0].toLowerCase();
    if (!name) throw new Error(`Unexpected "${peek() ?? "end of expression"}" at position ${pos + 1}.`);
    pos += name.length;

    // Own-property checks, so names like "constructor" aren't found on the prototype.
    if (Object.hasOwn(CONSTANTS, name)) return CONSTANTS[name];
    if (!Object.hasOwn(FUNCTIONS, name)) throw new Error(`Unknown name "${name}".`);

    if (!accept("(")) throw new Error(`"${name}" needs parentheses.`);
    const args = [nested(parseSum)];
    while (accept(",")) args.push(nested(parseSum));
    if (!accept(")")) throw new Error("Missing closing parenthesis.");
    return FUNCTIONS[name](...args);
  }

  const result = parseSum();
  if (pos < source.length) throw new Error(`Unexpected "${peek()}" at position ${pos + 1}.`);
  if (!Number.isFinite(result)) throw new Error("The result isn't a finite number.");
  // Hides binary rounding noise, such as 0.1 + 0.2 = 0.30000000000000004.
  return Number(result.toPrecision(15));
}

export const calculatorTool = tool({
  name: "calculator",
  description:
    "Evaluate an arithmetic expression exactly. Use it for any calculation instead of working it out yourself. Supports + - * / % ^, parentheses, pi, e, and abs, sqrt, cbrt, round, floor, ceil, sin, cos, tan (radians), log (base 10), ln, exp, pow, min, max.",
  parameters: z.object({ expression: z.string().describe("For example: (1200 * 1.08) / 12") }),
  execute: ({ expression }) => {
    try {
      return String(evaluateExpression(expression));
    } catch (err) {
      return `Couldn't calculate that: ${err instanceof Error ? err.message : "invalid expression."}`;
    }
  },
});
