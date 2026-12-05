/**
 * Minimal inline-markdown tokenizer for rich-fence bodies.
 *
 * Full MarkdownContent runs the whole preprocess + rich-fence pipeline (heavy,
 * recursive risk inside a fence body). This handles only the inline emphasis
 * that matters in step/callout/collapsible/quote bodies — bold, italic, inline
 * code — so fence bodies can use **bold**, *italic*, and `code` without pulling
 * in the full renderer. Lists/headings inside a fence body are intentionally
 * out of scope.
 */
import { readInlineCodeSpan } from "@/lib/markdown/inlineCode";

type InlineToken =
  | { type: "text"; value: string }
  | { type: "bold"; value: string }
  | { type: "italic"; value: string }
  | { type: "code"; value: string };

// Code is read first, by the one code-span reader (`inlineCode.ts`), so `**not bold**` inside
// code stays literal and `` `a``b` `` is one span, as markdown-it and `parseRichMathText`
// read it. Then bold (`**`), then italic (`*`). Underscore italics are deliberately omitted
// to avoid breaking snake_case identifiers.
const EMPHASIS_RE = /(\*\*[^*]+\*\*)|(\*[^*\n]+\*)/y;

export function parseInlineMarkdown(text: string): InlineToken[] {
  if (!text) return [];
  const tokens: InlineToken[] = [];
  let last = 0;
  const token = (at: number, next: InlineToken, end: number) => {
    if (at > last) tokens.push({ type: "text", value: text.slice(last, at) });
    tokens.push(next);
    last = end;
  };
  let i = 0;
  while (i < text.length) {
    if (text[i] === "`") {
      let openerEnd = i + 1;
      while (text[openerEnd] === "`") openerEnd += 1;
      const end = readInlineCodeSpan(text, i);
      if (end != null) token(i, { type: "code", value: text.slice(openerEnd, end - (openerEnd - i)) }, end);
      // A run that opens no span is literal ticks, the whole run.
      i = end ?? openerEnd;
      continue;
    }
    EMPHASIS_RE.lastIndex = i;
    const m = text[i] === "*" ? EMPHASIS_RE.exec(text) : null;
    if (m) {
      const [full, bold, italic] = m;
      const value = bold ? bold.slice(2, -2) : italic.slice(1, -1);
      token(i, { type: bold ? "bold" : "italic", value }, i + full.length);
      i += full.length;
      continue;
    }
    i += 1;
  }
  if (last < text.length) {
    tokens.push({ type: "text", value: text.slice(last) });
  }
  return tokens;
}
