/**
 * Reads the math keyboard's draft (`$3+1\times 2$`) into a tree the live answer evaluates.
 *
 * Only a calculation made of numbers is read: digits, + − × ÷, brackets, powers, roots,
 * fractions, %, !, π, e, trig, logs, |x|, ⌊x⌋, ⌈x⌉, mod, binomials, P(n, k) and ± or ∓
 * (`\pm`, `\mp`), between two terms or before one; `signs.ts` works out each branch. Anything
 * else — a letter, `=`, `<`, a thousands comma (`1,000`), an integral, a sum, a limit, an
 * empty box — is not a calculation, and `readCalculation` gives `null`: the composer then
 * shows no answer and Send asks the server as before.
 *
 * Precedence follows the server's reading (SymPy's, `docs/fixtures/live_answer_cases.json`
 * holds the two together): × ÷ mod and a written-together product share one level and run
 * left to right (`6÷2(1+2)` is 9; beside a ÷ a fraction typed with a tight slash is one
 * number, `3/4÷9/16` is 4/3), `^` binds tighter than a leading minus (`-3^2` is −9)
 * and groups to the right (`2^3^2` is 512). A power typed with raised digits is its caret,
 * as the server reads it (`3²`, `2⁻¹`, `2³⁺¹` is 2⁴; `docs/fixtures/script_glyphs.json`).
 */
import { guard, refuse } from "@/lib/fence/validate";
import { normalizeUnicodeScripts } from "@/lib/unicodeSupSub";

export type LiveFunction =
  | "sin" | "cos" | "tan" | "cot" | "sec" | "csc"
  | "asin" | "acos" | "atan" | "acot" | "asec" | "acsc"
  | "sinh" | "cosh" | "tanh" | "coth" | "sech" | "csch"
  | "asinh" | "acosh" | "atanh"
  | "log" | "ln" | "exp";

export const LIST_FUNCTIONS = ["mean", "median", "sum", "min", "max", "count", "stdev", "variance"] as const;
export type LiveMode = "calculator" | "shared";
export type ListFunction = (typeof LIST_FUNCTIONS)[number];
const LIST_FUNCTION = /^(?:\\operatorname\{([a-z]+)\}|([a-z]+))(?=\s*\()/;
const MAX_LIST_VALUES = 32;

export type LiveNode =
  | { kind: "number"; text: string }
  | { kind: "pi" }
  | { kind: "e" }
  | { kind: "add"; op: "+" | "-"; left: LiveNode; right: LiveNode }
  | { kind: "mul"; op: "*" | "/" | "mod"; left: LiveNode; right: LiveNode }
  | { kind: "neg"; operand: LiveNode }
  | { kind: "pow"; base: LiveNode; exponent: LiveNode }
  | { kind: "frac"; num: LiveNode; den: LiveNode }
  | { kind: "root"; index: LiveNode | null; radicand: LiveNode }
  | { kind: "factorial" | "percent" | "degrees" | "radians" | "abs" | "floor" | "ceil"; operand: LiveNode }
  | { kind: "call"; fn: LiveFunction; arg: LiveNode; base: LiveNode | null }
  | { kind: "list"; fn: ListFunction; args: LiveNode[] }
  | { kind: "binom" | "perm"; n: LiveNode; k: LiveNode }
  /** `2 \pm 3` (`left` null for `\pm 3`); `at` and `width` place the sign in the read text. */
  | { kind: "pm"; op: "pm" | "mp"; left: LiveNode | null; right: LiveNode; at: number; width: number };

/** A node's children (`left`, `operand`, `arg`, …), in their order. */
export const childrenOf = (node: LiveNode): LiveNode[] =>
  node.kind === "list" ? node.args :
    Object.values(node).filter((value): value is LiveNode => typeof value === "object" && value !== null);

/** A copy of `node` with each child replaced by `map(child)`. */
export function mapChildren(node: LiveNode, map: (child: LiveNode) => LiveNode): LiveNode {
  if (node.kind === "list") return { ...node, args: node.args.map(map) };
  const copy: Record<string, unknown> = { ...node };
  for (const [key, value] of Object.entries(node)) {
    if (typeof value === "object" && value !== null) copy[key] = map(value as LiveNode);
  }
  return copy as LiveNode;
}

/** The calculation, and the text it was read from (`math`, where a ± node's `at` points). */
export type LiveReading = { node: LiveNode; math: string };

const MAX_CALCULATION_LENGTH = 400;
const MAX_DEPTH = 48;

/** `\cot^{-1}` is acot; the hyperbolic keys with no inverse here are refused. */
const INVERSE: Partial<Record<string, LiveFunction>> = {
  sin: "asin", cos: "acos", tan: "atan", cot: "acot", sec: "asec", csc: "acsc",
  sinh: "asinh", cosh: "acosh", tanh: "atanh",
};
const NAMED: Record<string, LiveFunction> = {
  sin: "sin", cos: "cos", tan: "tan", cot: "cot", sec: "sec", csc: "csc",
  sinh: "sinh", cosh: "cosh", tanh: "tanh", coth: "coth", sech: "sech", csch: "csch",
  arcsin: "asin", arccos: "acos", arctan: "atan",
  log: "log", ln: "ln", exp: "exp",
};
/** The spacing commands the reader skips (`\,`, `\quad`, …). */
const SPACES = [",", ";", ":", "!", " ", "quad", "qquad"];
/** Spacing commands, and `\left` / `\right`, which only size the bracket after them. */
const SKIPPED = new Set([...SPACES, "left", "right"]);
/** One space the reader skips, white or a spacing command, as a regular expression's source. */
export const LATEX_SPACE = String.raw`(?:\s|\\(?:${SPACES.map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})(?![A-Za-z]))`;
const SPACE_RUN = new RegExp(`${LATEX_SPACE}+`, "g");
const TIMES = new Set(["*", "×", "·"]);
const DIVIDE = new Set(["/", "÷"]);

// A division sign in the draft: beside it, a fraction typed with a tight slash (`3/4÷9/16`)
// is one number, as the server reads it (`math/solve/typed_fractions.py`).
const DIVISION_SIGN = /÷|\\div(?![A-Za-z])/;
// The denominator of such a fraction: whole digits, then no name, decimal, bracket, slash,
// factorial, percent or power (`1/2^3` keeps its order); a command other than an operator (`\pi`)
// is a name, while `\times`, `\cdot` and `\div` end the fraction as a sign would.
const TYPED_DENOMINATOR = /^\/(\d+)(?![\d.(/!A-Za-zπ]|(?:\s|\\[,;: ])*\\?%|\s*(?:\^|\*\*)|\\(?!(?:times|cdot|div)(?![A-Za-z]))[A-Za-z])/;
// A power right before the numerator: `2 ^ 1/2` keeps its order, as the server's
// `_CALL_BEFORE` reads it (a root or a function before one never reaches here: the reader
// needs a bracket after it).
const POWER_BEFORE = /(?:\^|\*\*)[ \t]*$/;
const WHOLE_FRACTION = new RegExp(
  String.raw`^\\[dt]?frac${LATEX_SPACE}*\{${LATEX_SPACE}*(\d+)${LATEX_SPACE}*\}${LATEX_SPACE}*\{${LATEX_SPACE}*(\d+)${LATEX_SPACE}*\}`,
);
const SIGNED_POWER_BEFORE = new RegExp(String.raw`(?:\^|\*\*)(?:[+\-−]|${LATEX_SPACE})*$`);

class Reader {
  private pos = 0;
  private depth = 0;
  /** Where the last `\frac` read starts and ends. */
  private lastFraction = { start: -1, end: -1 };
  private readonly typedFractions: boolean;

  constructor(private readonly src: string, private readonly calculator: boolean) {
    this.typedFractions = DIVISION_SIGN.test(src);
  }

  read(): LiveNode {
    const node = this.expression();
    this.space();
    if (this.pos !== this.src.length) refuse();
    return node;
  }

  private fail(): never {
    return refuse();
  }

  /** The command at the cursor (`\frac` → `frac`, `\%` → `%`), without moving. */
  private command(): string | null {
    if (this.src[this.pos] !== "\\") return null;
    const word = /^[A-Za-z]+/.exec(this.src.slice(this.pos + 1));
    return word ? word[0] : (this.src[this.pos + 1] ?? null);
  }

  private take(command: string): boolean {
    if (this.command() !== command) return false;
    this.pos += command.length + 1;
    return true;
  }

  private space(): void {
    for (;;) {
      if (/\s/.test(this.src[this.pos] ?? "")) this.pos += 1;
      else if (SKIPPED.has(this.command() ?? "")) this.pos += (this.command() ?? "").length + 1;
      else return;
    }
  }

  private peek(): string {
    this.space();
    return this.src[this.pos] ?? "";
  }

  private expect(char: string): void {
    if (this.peek() !== char) this.fail();
    this.pos += 1;
  }

  private expression(): LiveNode {
    this.depth += 1;
    if (this.depth > MAX_DEPTH) this.fail();
    let left = this.term();
    for (;;) {
      const c = this.peek();
      if (c === "+" || c === "-" || c === "−") {
        this.pos += 1;
        left = { kind: "add", op: c === "+" ? "+" : "-", left, right: this.term() };
        continue;
      }
      const sign = this.plusMinus();
      if (!sign) break;
      left = { kind: "pm", ...sign, left, right: this.term() };
    }
    this.depth -= 1;
    return left;
  }

  /** `\pm`, `±`, `\mp` or `∓` at the cursor, taken, with where it stood. */
  private plusMinus(): { op: "pm" | "mp"; at: number; width: number } | null {
    this.space();
    const at = this.pos;
    const c = this.src[at];
    if (c === "±" || c === "∓") {
      this.pos += 1;
      return { op: c === "±" ? "pm" : "mp", at, width: 1 };
    }
    if (this.take("pm")) return { op: "pm", at, width: this.pos - at };
    if (this.take("mp")) return { op: "mp", at, width: this.pos - at };
    return null;
  }

  private term(): LiveNode {
    this.space();
    let start = this.pos;
    let left = this.unary();
    let divided = false;
    for (;;) {
      const c = this.peek();
      const op = this.operator(c);
      if (op) {
        this.space();
        start = this.pos;
        divided = op !== "*";
        left = { kind: "mul", op, left, right: this.unary() };
      } else if (this.startsFactor() || (!divided && this.numberAfterFraction(start))) {
        // Written together (`2(3+1)`, `2\pi`, `3\sqrt{2}`, `\frac{4}{4}5`): a product on the same level.
        start = this.pos;
        left = { kind: "mul", op: "*", left, right: this.power() };
      } else {
        return left;
      }
    }
  }

  /** `\frac{4}{4}5`: a number right after a fraction that is the whole factor before it. */
  private numberAfterFraction(start: number): boolean {
    const { start: from, end } = this.lastFraction;
    return from === start && /^[\d.]/.test(this.peek()) && this.src.slice(end, this.pos).replace(SPACE_RUN, "") === "";
  }

  private operator(c: string): "*" | "/" | "mod" | null {
    if (TIMES.has(c) || DIVIDE.has(c)) {
      this.pos += 1;
      return TIMES.has(c) ? "*" : "/";
    }
    if (this.take("times") || this.take("cdot")) return "*";
    if (this.take("div")) return "/";
    if (this.take("bmod")) return "mod";
    return null;
  }

  /** What may follow a factor with no sign between them. A digit may not (`2 3`), but after a fraction. */
  private startsFactor(): boolean {
    const c = this.peek();
    if (c === "(" || c === "[" || c === "π") return true;
    if (c === "e") return !/[A-Za-z]/.test(this.src[this.pos + 1] ?? "");
    if (c === "P") return this.src[this.pos + 1] === "(";
    if (this.listName()) return true;
    const command = this.command();
    if (!command) return false;
    return (
      command in NAMED ||
      ["frac", "dfrac", "tfrac", "sqrt", "pi", "lfloor", "lceil", "binom"].includes(command)
    );
  }

  private unary(): LiveNode {
    const c = this.peek();
    if (c === "-" || c === "−") {
      this.pos += 1;
      return { kind: "neg", operand: this.unary() };
    }
    if (c === "+") {
      this.pos += 1;
      return this.unary();
    }
    const sign = this.plusMinus();
    if (sign) return { kind: "pm", ...sign, left: null, right: this.unary() };
    return this.power();
  }

  private power(): LiveNode {
    const base = this.postfix();
    if (this.peek() !== "^") return base;
    this.pos += 1;
    if (this.peek() === "{") {
      const save = this.pos;
      this.pos += 1;
      if (this.take("circ") && this.peek() === "}") {
        this.pos += 1;
        return { kind: "degrees", operand: base };
      }
      this.pos = save;
      const exponent = this.group();
      if (this.peek() === "!") this.fail(); // `2^{3}!`: (2³)! or 2^(3!)
      return { kind: "pow", base, exponent };
    }
    // A typed `2^3`: the exponent is one signed factor, grouping to the right.
    const c = this.peek();
    if (c !== "-" && c !== "−") return { kind: "pow", base, exponent: this.power() };
    this.pos += 1;
    return { kind: "pow", base, exponent: { kind: "neg", operand: this.power() } };
  }

  private postfix(): LiveNode {
    let node = this.primary();
    for (;;) {
      const c = this.peek();
      if (c === "!") {
        this.pos += 1;
        if (this.peek() === "!") this.fail(); // `3!!`: a double factorial or (3!)!
        node = { kind: "factorial", operand: node };
      } else if (c === "°") {
        this.pos += 1;
        node = { kind: "degrees", operand: node };
      } else if (this.take("%") || (this.calculator && c === "%")) {
        if (c === "%") this.pos += 1;
        node = { kind: "percent", operand: node };
      } else if (this.src.startsWith("\\mathrm{rad}", this.pos)) {
        this.pos += "\\mathrm{rad}".length;
        node = { kind: "radians", operand: node };
      } else {
        return node;
      }
    }
  }

  private group(): LiveNode {
    this.expect("{");
    const node = this.expression();
    this.expect("}");
    return node;
  }

  private closed(open: string, close: string): LiveNode {
    this.expect(open);
    const node = this.expression();
    this.expect(close);
    return node;
  }

  /**
   * `7\frac{1}{3}` is seven and a third, as the server reads it (`modules/math/mixed_number.py`).
   * A whole number beside any other fraction of whole numbers (`7\frac{4}{3}`) is no number a
   * book writes, nor clearly a product: refused.
   */
  private mixedFraction(whole: string, start: number): LiveNode | null {
    const after = this.pos;
    this.space(); // `7 \frac{1}{3}` and `7\,\frac{1}{3}` are one number too
    const found = WHOLE_FRACTION.exec(this.src.slice(this.pos));
    const mixed = this.readMixed(found, whole, start);
    if (!mixed) this.pos = after;
    return mixed;
  }

  private readMixed(found: RegExpExecArray | null, whole: string, start: number): LiveNode | null {
    if (!found || whole.includes(".")) return null;
    if (SIGNED_POWER_BEFORE.test(this.src.slice(0, start))) return null; // `2^3\frac{1}{2}` is 2³ × ½
    const [text, top, bottom] = found as unknown as [string, string, string];
    if (/^0|^\d{3}/.test(top) || Number(top) >= Number(bottom)) this.fail();
    this.pos += text.length;
    if (this.peek() === "^") this.fail(); // `2\frac{1}{2}^{2}`: the power of which part?
    const fraction: LiveNode = { kind: "frac", num: { kind: "number", text: top }, den: { kind: "number", text: bottom } };
    return { kind: "add", op: "+", left: { kind: "number", text: whole }, right: fraction };
  }

  /** `3/4` beside a division sign, read as one number; a decimal's or a power's digits are none. */
  private typedFraction(num: LiveNode & { kind: "number" }, start: number): LiveNode {
    if (!this.typedFractions || num.text.includes(".")) return num;
    // Right after `\div` (`3/4\div9/16`) the `v` before the digits is the sign's own.
    const afterDiv = this.src.slice(Math.max(0, start - 4), start) === "\\div";
    if (!afterDiv && /[\w.^/)π]/.test(this.src[start - 1] ?? "")) return num;
    if (POWER_BEFORE.test(this.src.slice(0, start))) return num;
    const den = TYPED_DENOMINATOR.exec(this.src.slice(this.pos));
    if (!den) return num;
    this.pos += den[0].length;
    return { kind: "frac", num, den: { kind: "number", text: den[1]! } };
  }

  private primary(): LiveNode {
    const c = this.peek();
    const number = /^(?:\d+(?:\.\d+)?|\.\d+)/.exec(this.src.slice(this.pos));
    if (number) {
      this.pos += number[0].length;
      if (this.src[this.pos] === ".") this.fail(); // `3.` or `1.2.3`: still being typed
      // `1e-3` is a thousandth to the server, e − 3 on the keypad: neither is shown.
      if (/^e[+\-−]\d/.test(this.src.slice(this.pos))) this.fail();
      // `05` or the `000` of `P(10,000)`: no number is written so; a comma is no separator.
      if (/^0\d/.test(number[0])) this.fail();
      const mixed = this.mixedFraction(number[0], this.pos - number[0].length);
      if (mixed) return mixed;
      return this.typedFraction({ kind: "number", text: number[0] }, this.pos - number[0].length);
    }
    if (c === "(") return this.closed("(", ")");
    if (c === "[") return this.closed("[", "]");
    if (c === "{") return this.group();
    if (c === "|") return { kind: "abs", operand: this.closed("|", "|") };
    if (c === "π" || (c === "e" && !/[A-Za-z]/.test(this.src[this.pos + 1] ?? ""))) {
      this.pos += 1;
      return { kind: c === "π" ? "pi" : "e" };
    }
    if (c === "P" && this.src[this.pos + 1] === "(") return this.perm();
    const list = this.listName();
    if (list) return this.listCall(list);
    if (c === "\\") return this.commandPrimary();
    return this.fail();
  }

  private listName(): { fn: ListFunction; width: number } | null {
    if (!this.calculator) return null;
    const match = LIST_FUNCTION.exec(this.src.slice(this.pos));
    if (!match) return null;
    const fn = LIST_FUNCTIONS.find((name) => name === (match[1] ?? match[2]));
    return fn ? { fn, width: match[0].length } : null;
  }

  private listCall({ fn, width }: { fn: ListFunction; width: number }): LiveNode {
    this.pos += width;
    this.expect("(");
    const args = [this.expression()];
    while (this.peek() === ",") {
      if (args.length >= MAX_LIST_VALUES) this.fail();
      this.pos += 1;
      args.push(this.expression());
    }
    this.expect(")");
    return { kind: "list", fn, args };
  }

  private perm(): LiveNode {
    this.pos += 1;
    this.expect("(");
    const n = this.expression();
    this.expect(",");
    const k = this.expression();
    this.expect(")");
    return { kind: "perm", n, k };
  }

  private commandPrimary(): LiveNode {
    const start = this.pos;
    if (this.take("frac") || this.take("dfrac") || this.take("tfrac")) {
      const node: LiveNode = { kind: "frac", num: this.group(), den: this.group() };
      this.lastFraction = { start, end: this.pos };
      return node;
    }
    if (this.take("sqrt")) {
      const index = this.peek() === "[" ? this.closed("[", "]") : null;
      return { kind: "root", index, radicand: this.group() };
    }
    if (this.take("pi")) return { kind: "pi" };
    if (this.take("binom")) return { kind: "binom", n: this.group(), k: this.group() };
    if (this.take("lfloor")) return this.until("floor", "rfloor");
    if (this.take("lceil")) return this.until("ceil", "rceil");
    const name = this.command();
    if (name && name in NAMED) {
      this.pos += name.length + 1;
      return this.call(name);
    }
    return this.fail();
  }

  private until(kind: "floor" | "ceil", close: string): LiveNode {
    const operand = this.expression();
    this.space();
    if (!this.take(close)) this.fail();
    return { kind, operand };
  }

  private call(name: string): LiveNode {
    let fn = NAMED[name]!;
    let base: LiveNode | null = null;
    if (fn === "log" && this.peek() === "_") {
      this.pos += 1;
      base = this.group();
    }
    if (this.peek() === "^") {
      // Only the inverse, as the keys type it (`\cot^{-1}`); `\sin^{2}` is not read.
      if (!this.src.startsWith("^{-1}", this.pos)) this.fail();
      const inverse = INVERSE[name];
      if (!inverse) this.fail();
      this.pos += "^{-1}".length;
      fn = inverse;
    }
    const c = this.peek();
    const arg = c === "(" ? this.closed("(", ")") : c === "{" ? this.group() : this.fail();
    return { kind: "call", fn, arg, base };
  }
}

/**
 * The calculation a draft holds, or `null`. A draft is one `$…$` span the keys typed (or
 * plain text with a digit, as `3+1*2` typed on the phone's own keyboard); words around
 * it make it a question for the server.
 */
export function readCalculation(draft: string, mode: LiveMode): LiveReading | null {
  const text = draft.trim();
  if (!text || text.length > MAX_CALCULATION_LENGTH) return null;
  let math = text;
  if (text.includes("$")) {
    const span = /^\$([^$]+)\$$/.exec(text);
    if (!span) return null;
    math = span[1]!;
  } else if (!/\d/.test(text)) {
    return null;
  }
  const src = normalizeUnicodeScripts(math);
  return guard(() => ({ node: new Reader(src, mode === "calculator").read(), math: src }));
}
