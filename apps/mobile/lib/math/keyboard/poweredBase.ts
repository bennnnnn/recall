import { trailingNumberStart } from "@/lib/textRuns";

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

/** Where the value ending at `end` starts: a number, a letter, a symbol, brackets, a command's boxes. */
function valueStart(text: string, end: number): number | null {
  const before = text.slice(0, end);
  const number = trailingNumberStart(before, end);
  if (number !== null) return number;
  if (NAMED.test(before)) return null;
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

/**
 * Where the value a power already ends on starts (`2^{2}` before the caret), or null: a second
 * power goes on the whole of it, in brackets, since `2^{2}^{-1}` is no maths.
 */
export function poweredValueStart(text: string, caret: number): number | null {
  const end = text.slice(0, caret).trimEnd().length;
  if (text[end - 1] !== "}") return null;
  const open = openerOf(text, end);
  if (open === null || text[open - 1] !== "^" || /^[+-]?$/.test(text.slice(open + 1, end - 1))) return null;
  return valueStart(text, open - 1);
}
