/**
 * CommonMark inline code spans, as markdown-it reads them.
 *
 * A code span binds tighter than anything else on the line: markdown-it
 * cuts it out before our `$...$` maths split ever sees the text. Every
 * string-level pass that pairs dollars must agree, or it pairs a `$` with a
 * dollar on the far side of a code span and rewrites the code between them.
 * The API's twin is apps/api/app/services/text/inline_code.py.
 */

/** True when an odd run of backslashes escapes `text[at]`. */
export function escapedAt(text: string, at: number): boolean {
  let slashes = 0;
  for (let i = at - 1; i >= 0 && text[i] === "\\"; i -= 1) slashes += 1;
  return slashes % 2 === 1;
}

/** A line that opens a block of its own: a list item, a heading or a table row. */
const BLOCK_START = /(?:[-*+][ \t]|[0-9]{1,9}[.)][ \t]|#{1,6}(?:[ \t\n]|$)|\|)/y;
/** A block that is one line only: a heading or a table row. */
const ONE_LINE_BLOCK = /(?:#{1,6}(?:[ \t\n]|$)|\|)/y;

/** The first non-blank, non-tab index at or after `at`: where a line's text starts. */
function lineTextStart(text: string, at: number): number {
  while (text[at] === " " || text[at] === "\t") at += 1;
  return at;
}

/** True when the sticky `pattern` matches at `at`. */
function opensAt(pattern: RegExp, text: string, at: number): boolean {
  pattern.lastIndex = at;
  return pattern.test(text);
}

/** Where the inline content holding `from` ends: the line's end in a heading or table row;
 * otherwise the first blank line, or line opening a list item, heading or table row
 * (markdown-it reads each of those as its own block, so no code span crosses into one). */
function paragraphEnd(text: string, from: number): number {
  const lineEnd = text.indexOf("\n", from);
  if (opensAt(ONE_LINE_BLOCK, text, lineTextStart(text, text.lastIndexOf("\n", from - 1) + 1))) {
    return lineEnd < 0 ? text.length : lineEnd;
  }
  for (let nl = lineEnd; nl >= 0; nl = text.indexOf("\n", nl + 1)) {
    const next = lineTextStart(text, nl + 1);
    if (text[next] === "\n" || opensAt(BLOCK_START, text, next)) return nl;
  }
  return text.length;
}

/**
 * End (exclusive) of the complete code span whose backtick run starts at
 * `start`, or null when that run opens nothing: an escaped tick, the middle
 * of a run, or a run with no closing run of the same length in its paragraph.
 */
export function readInlineCodeSpan(text: string, start: number): number | null {
  if (text[start] !== "`" || text[start - 1] === "`" || escapedAt(text, start)) return null;
  let openerEnd = start + 1;
  while (text[openerEnd] === "`") openerEnd += 1;
  const length = openerEnd - start;
  const stop = paragraphEnd(text, openerEnd);
  for (let tick = text.indexOf("`", openerEnd); tick >= 0 && tick < stop;) {
    let runEnd = tick + 1;
    while (text[runEnd] === "`") runEnd += 1;
    if (runEnd - tick === length) return runEnd;
    tick = text.indexOf("`", runEnd);
  }
  return null;
}

/**
 * True while the backtick run at `start` may still become a code span as more text streams
 * in: it opens (not escaped, not mid-run), no closer has arrived, and its paragraph has not
 * ended. A run whose paragraph a blank or block line has ended is literal ticks.
 */
export function codeSpanMayStillClose(text: string, start: number): boolean {
  if (text[start] !== "`" || text[start - 1] === "`" || escapedAt(text, start)) return false;
  if (readInlineCodeSpan(text, start) != null) return false;
  let openerEnd = start + 1;
  while (text[openerEnd] === "`") openerEnd += 1;
  return paragraphEnd(text, openerEnd) === text.length;
}

/** True when a complete code span opens anywhere in `[from, to)`. */
export function codeSpanOpensWithin(text: string, from: number, to: number): boolean {
  for (let i = text.indexOf("`", from); i >= 0 && i < to; i = text.indexOf("`", i + 1)) {
    if (readInlineCodeSpan(text, i) != null) return true;
  }
  return false;
}
