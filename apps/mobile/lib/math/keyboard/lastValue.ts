import { isCursorInsideInlineMath } from "@/lib/math/keyboard/formulaMarks";
import { LIST_FUNCTIONS } from "@/lib/math/live/read";

/**
 * The value a power key would act on: where it starts, whether a power goes on it only in
 * brackets (a power, a `%` or a `!` already ends it, or it is a mixed number), and whether it is
 * a whole number, which a fraction right after it makes a mixed one. `powered`: a power is the
 * last thing on it.
 */
type Value = { start: number; marked: boolean; whole?: boolean; powered?: boolean };

/** An operator that works on what comes next, its limits (`\int_{0}^{1}`) included. */
const OPERATOR = /^\\(?:i*int|oint|sum|prod|lim)$/;
/** `\frac{d}{dx}`, `\frac{d^{2}}{dx^{2}}`, `\frac{\partial}{\partial y}`: the same. */
const DERIVATIVE = /^\\frac\{(?:d|\\partial ?)(?:\^\{\d+\})?\}\{(?:d|\\partial )(?:[A-Za-z]|\{[A-Za-z]\})(?:\^\{\d+\})?\}$/;
/** A sign or a relation: what follows it is a new value. */
const SIGN =
  /^\\(?:times|div|cdot|pm|mp|leq?|geq?|neq?|approx|equiv|cong|sim|bmod|to|in|notin|subset|subseteq|cup|cap|perp|parallel|angle|triangle|therefore|forall|exists|Rightarrow|Leftrightarrow|partial|nabla|begin|end)$/;
/** A name that takes the brackets after it: `\cot^{-1}(2)` is one value. */
const FUNCTION = /^\\(?:arc)?(?:sin|cos|tan|cot|sec|csc)h?$|^\\(?:log|ln|exp|operatorname)$/;
/** The same, typed as letters: `mean(1,2)`, `P(5,2)`, `f(x)`. */
const CALLED = new RegExp(`(?:${LIST_FUNCTIONS.join("|")}|[PCfgh])(?=\\()`, "y");
const BOXES: Readonly<Record<string, number>> = {
  "\\frac": 2, "\\dfrac": 2, "\\tfrac": 2, "\\binom": 2, "\\sqrt": 1, "\\vec": 1, "\\mathrm": 1, "\\mathbb": 1,
  "\\text": 1, "\\operatorname": 1, "\\overline": 1, "\\bar": 1, "\\hat": 1,
};

/** The fraction of a mixed number, `2\frac{1}{2}`. */
const WHOLE_FRACTION = /^\\[dt]?frac\{\s*\d+\s*\}\{\s*\d+\s*\}$/;
const RADIANS = /\\mathrm\{rad\}/y;

const SPACE = /\s+|\\[,;:! ]|\\q?quad(?![A-Za-z])/y;
const NUMBER = /\d+(?:\.\d*)?|\.\d*/y;
/** `2^10`, `2^-1`: a power typed without its box. */
const BARE_POWER = /[+-]?(?:\d+(?:\.\d*)?|\.\d+)/y;
const COMMAND = /\\[A-Za-z]+/y;
const OPENS = /(?:\\left\s*)?(?:[([{]|\\\{)|\\left\s*\||\\l(?:floor|ceil)(?![A-Za-z])/y;
const CLOSES = /(?:\\right\s*)?(?:[)\]}]|\\\})|\\right\s*\||\\r(?:floor|ceil)(?![A-Za-z])/y;
const MARK = /\\?%|!|°/y;
const MAX_DEPTH = 60;

/**
 * Reads the maths before the caret from the left, value by value, so where the last one starts
 * is known and never guessed backwards from its closing mark. A caret inside an open bracket or
 * box is asked about that box's own row.
 */
class RowReader {
  private pos: number;
  private depth = 0;
  /** The last value of the row the caret stands in; unset until the text runs out. */
  private caretRow: Value | null | undefined;

  constructor(private readonly src: string, from: number) {
    this.pos = from;
  }

  read(): Value | null {
    const last = this.row(null);
    return this.caretRow === undefined ? last : this.caretRow;
  }

  private take(pattern: RegExp): string | null {
    pattern.lastIndex = this.pos;
    const found = pattern.exec(this.src);
    if (!found) return null;
    this.pos += found[0].length;
    return found[0];
  }

  /** The row's last value, up to the bracket or bar that closes it. */
  private row(closer: "bracket" | "bar" | null): Value | null {
    const from = this.pos;
    let last: Value | null = null;
    this.depth += 1;
    while (this.pos < this.src.length && this.depth < MAX_DEPTH) {
      if (this.take(SPACE)) continue;
      // The two bars look alike: one closes only after a value, and only when one is open.
      if (closer === "bar" && last && this.src[this.pos] === "|") {
        this.pos += 1;
        this.depth -= 1;
        return last;
      }
      const start = this.pos;
      if (this.take(CLOSES)) {
        if (closer === "bracket") {
          this.depth -= 1;
          return last;
        }
        last = { start: from, marked: false }; // closed here, opened nowhere
        continue;
      }
      last = this.next(start, last);
    }
    if (this.caretRow === undefined) this.caretRow = last;
    this.depth -= 1;
    return last;
  }

  /** The last value once the piece at `start` is read. */
  private next(start: number, last: Value | null): Value | null {
    if (this.take(MARK)) return last && { start: last.start, marked: true };
    if (last && this.take(RADIANS)) return { start: last.start, marked: last.marked };
    const c = this.src[start]!;
    if (c === "'") {
      this.pos += 1;
      return last;
    }
    if (c === "^" || c === "_") return this.script(last);
    if (c === "|") {
      this.pos += 1;
      this.row("bar");
      return { start, marked: false };
    }
    if (this.take(OPENS)) {
      this.row("bracket");
      return { start, marked: false };
    }
    const number = this.take(NUMBER);
    if (number) return { start, marked: false, whole: !number.includes(".") };
    const command = this.take(COMMAND);
    if (command) {
      const value = this.command(command, start);
      const mixed = last?.whole && WHOLE_FRACTION.test(this.src.slice(start, this.pos));
      return mixed ? { start: last.start, marked: true } : value;
    }
    if (this.take(CALLED)) return this.call(start);
    this.pos += 1;
    return /[A-Za-z]/.test(c) ? { start, marked: false } : null;
  }

  /** `_{1}` is part of its value, `^{2}` a mark on it; `0^{+}` is a limit's side, no power. */
  private script(last: Value | null): Value | null {
    const power = this.src[this.pos] === "^";
    this.pos += 1;
    const from = this.pos;
    if (!power || !this.take(BARE_POWER)) this.box();
    const side = /^\{[+-]\}$/.test(this.src.slice(from, this.pos));
    const powered = power && !side;
    return last && { start: last.start, marked: last.marked || powered, powered };
  }

  /** A box in braces, or the one character TeX takes without them. */
  private box(): void {
    this.take(SPACE);
    if (this.take(OPENS)) this.row("bracket");
    else if (!this.take(COMMAND)) this.pos += 1;
  }

  private command(name: string, start: number): Value | null {
    if (SIGN.test(name)) return null;
    if (OPERATOR.test(name)) {
      this.scripts();
      return null;
    }
    if (name === "\\sqrt" && this.src[this.pos] === "[") this.box();
    for (let box = 0; box < (BOXES[name] ?? 0) && this.pos < this.src.length; box += 1) this.box();
    if (FUNCTION.test(name)) return this.call(start);
    return DERIVATIVE.test(this.src.slice(start, this.pos)) ? null : { start, marked: false };
  }

  /** Reads the scripts here; whether one was a power. */
  private scripts(): boolean {
    let powered = false;
    while (this.src[this.pos] === "^" || this.src[this.pos] === "_") {
      powered ||= this.src[this.pos] === "^";
      this.pos += 1;
      if (!this.take(BARE_POWER)) this.box();
    }
    return powered;
  }

  /**
   * A function and its brackets are one value, marked by a power of its own: `\sin^{2}(x)^{2}`
   * reads two ways. Without the brackets, that power still awaits what it works on.
   */
  private call(start: number): Value | null {
    const powered = this.scripts();
    this.take(SPACE);
    if (/[([{]|\\left/y.test(this.src.slice(this.pos, this.pos + 5)) && this.take(OPENS)) {
      this.row("bracket");
      return { start, marked: powered };
    }
    return powered ? null : { start, marked: false };
  }
}

function lastValue(text: string, caret: number): Value | null {
  return new RowReader(text.slice(0, caret), text.lastIndexOf("$", caret - 1) + 1).read();
}

/** In a sentence only a number, a lone letter or a closed bracket right at the caret is a value: "Find " is none. */
const VALUE_IN_WORDS = /(?:\d|[)\]|}]|(?:^|[^\p{L}\p{M}'’])[A-Za-z])$/u;

/** Whether what stands before the caret can take a power, an index or a `!`. */
export function endsOnValue(text: string, caret: number): boolean {
  if (!isCursorInsideInlineMath(text, caret) && !VALUE_IN_WORDS.test(text.slice(0, caret))) return false;
  return !/[!%°]\s*$/.test(text.slice(0, caret)) && lastValue(text, caret) !== null;
}

/** Whether a whole value stands before the caret, one ending on a mark (`5!`, `50\%`) too. */
export function endsOnWholeValue(text: string, caret: number): boolean {
  return lastValue(text, caret) !== null;
}

/**
 * Where the value before the caret starts when it already ends on a power, a `%` or a `!`
 * (`2^{2}`, `50\%`, `5!`) or is a mixed number, or null: a power or a `!`
 * goes on the whole of it, in brackets, since `2^{2}^{-1}` is no maths and `5!^{2}` reads two ways.
 */
export function markedValueStart(text: string, caret: number): number | null {
  const value = lastValue(text, caret);
  return value?.marked ? value.start : null;
}

/** The same for `%`, `°` and `rad`, which only a power needs in brackets: `(2^{3})\%`, but `2\frac{1}{2}\%`. */
export function poweredValueStart(text: string, caret: number): number | null {
  const value = lastValue(text, caret);
  return value?.powered ? value.start : null;
}
