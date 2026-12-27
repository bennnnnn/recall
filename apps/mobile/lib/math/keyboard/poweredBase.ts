import { trailingNumberStart } from "@/lib/textRuns";

/** A command that takes a value after it: its last letter is nothing a power could stand on. */
const AWAITS_VALUE =
  /\\(?:times|div|cdot|pm|mp|leq?|geq?|neq?|approx|equiv|cong|sim|bmod|to|in|notin|subset|subseteq|cup|cap|perp|parallel|angle|triangle|therefore|forall|exists|Rightarrow|Leftrightarrow|i*int|oint|partial|nabla)$/;

/** An operator with its boxes filled (`\int_{0}^{1}`, `\lim_{x\to 0}`): it works on what comes next. */
const OPERATOR = /\\(?:i*int|oint|sum|prod|lim)$/;
/** `\frac{d}{dx}`, `\frac{d^{2}}{dx^{2}}`, `\frac{\partial}{\partial y}`: the same. */
const DERIVATIVE = /\\frac\{(?:d|\\partial ?)(?:\^\{\d+\})?\}\{(?:d|\\partial )(?:[A-Za-z]|\{[A-Za-z]\})(?:\^\{\d+\})?\}$/;

/** Whether `before` ends on an operator that is still to be given what it works on. */
function awaitsValue(before: string): boolean {
  if (AWAITS_VALUE.test(before) || DERIVATIVE.test(before)) return true;
  let end = before.length;
  // Its limits, one or two boxes.
  for (let boxes = 0; boxes < 2 && before[end - 1] === "}"; boxes += 1) {
    const open = openerOf(before, end);
    if (open === null || !/[_^]/.test(before[open - 1] ?? "")) return false;
    end = open - 1;
  }
  return end < before.length && OPERATOR.test(before.slice(0, end));
}

/** Whether what stands before the caret can take a power, an index or a `!`. */
export function endsOnValue(text: string, start: number): boolean {
  const before = text.slice(0, start).trimEnd();
  return /[0-9a-zA-Z.)\]}|]$/.test(before) && !awaitsValue(before);
}

/** A name whose power is part of it (`\cot^{-1}`, `\sum^{n}`), never a value raised. */
const NAMED = /\\(?:arc)?(?:sin|cos|tan|cot|sec|csc|sinh|cosh|tanh|log|ln|lim|int|iint|iiint|oint|sum|prod)$/;
const OPENER: Readonly<Record<string, string>> = { "}": "{", ")": "(", "]": "[" };

/** Where the group closing just before `end` opens. */
function openerOf(text: string, end: number): number | null {
  const close = text[end - 1] ?? "";
  const open = OPENER[close];
  if (!open) return null;
  let depth = 0;
  for (let i = end - 1; i >= 0; i -= 1) {
    if (text[i] === "$") return null;
    if (text[i] === close) depth += 1;
    else if (text[i] === open && (depth -= 1) === 0) return i;
  }
  return null;
}

/**
 * Where the `|` closing just before `end` opens. The two bars look alike: one opens after an
 * operator or a bracket, or with no bar open (`2|3|`), and closes after a value.
 */
function barOpener(text: string, end: number): number | null {
  const open: { mark: string; at: number }[] = [];
  for (let i = text.lastIndexOf("$", end - 1) + 1; i < end; i += 1) {
    const mark = text[i]!;
    const top = open.at(-1);
    if (mark === "|") {
      const before = text.slice(Math.max(0, i - 20), i).trimEnd();
      const closes = top?.mark === "|" && top.at < i - 1 && (endsOnValue(before, i) || /[!%]$/.test(before));
      if (!closes) open.push({ mark, at: i });
      else if (i === end - 1) return top.at;
      else open.pop();
    } else if ("({[".includes(mark)) open.push({ mark, at: i });
    else if (top && OPENER[mark] === top.mark) open.pop();
  }
  return null;
}

/** Where the `\lfloor` or `\lceil` of the closer at the end of `before` stands. */
function roundedOpener(before: string, name: string): number | null {
  const open: number[] = [];
  for (const found of before.matchAll(new RegExp(`\\\\([lr])${name}`, "g"))) {
    if (found[1] === "l") open.push(found.index);
    else if (found.index + found[0].length === before.length) return open.at(-1) ?? null;
    else open.pop();
  }
  return null;
}

/** Where the value ending at `end` starts: a number, a letter, a symbol, brackets, a command's boxes. */
function valueStart(text: string, caret: number): number | null {
  const before = text.slice(0, caret).trimEnd(); // `\pi ` keeps its key's space
  const end = before.length;
  const number = trailingNumberStart(before, end);
  if (number !== null) return text[number - 1] === "." ? number - 1 : number;
  if (NAMED.test(before)) return null;
  if (before.endsWith("|")) return barOpener(text, end);
  const rounded = /\\r(floor|ceil)$/.exec(before);
  if (rounded) return roundedOpener(before, rounded[1]!);
  const name = /(?:\\[A-Za-z]+|[A-Za-z])$/.exec(before);
  if (name) return name.index;
  let open = openerOf(text, end);
  if (open === null) return null;
  // A fraction's two boxes, a root's index and its box.
  while (text[open - 1] === "}" || text[open - 1] === "]") {
    const earlier = openerOf(text, open);
    if (earlier === null) return null;
    open = earlier;
  }
  if (text[open - 1] === "_") return valueStart(text, open - 1);
  if (text[open - 1] === "^") return null;
  const command = /\\[A-Za-z]+$/.exec(text.slice(0, open));
  return command ? command.index : open;
}

/** Where the mark ending at `end` starts, if a power, a `%` or a `!` ends there. */
function endMarkStart(text: string, end: number): number | null {
  const last = text[end - 1];
  if (last === "!") return end - 1;
  if (last === "%") return text[end - 2] === "\\" ? end - 2 : end - 1;
  if (last !== "}") return null;
  const open = openerOf(text, end);
  if (open === null || text[open - 1] !== "^" || /^[+-]?$/.test(text.slice(open + 1, end - 1))) return null;
  return open - 1;
}

/**
 * Where the value before the caret starts when it already ends on a power, a `%` or a `!`
 * (`2^{2}`, `50\%`, `5!`), or null: a power goes on the whole of it, in brackets, since
 * `2^{2}^{-1}` is no maths and `5!^{2}` reads two ways.
 */
export function markedValueStart(text: string, caret: number): number | null {
  const end = text.slice(0, caret).trimEnd().length;
  let at = end;
  for (let mark = endMarkStart(text, at); mark !== null; mark = endMarkStart(text, at)) at = mark;
  return at === end ? null : valueStart(text, at);
}
