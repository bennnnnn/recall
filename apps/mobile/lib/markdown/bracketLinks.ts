/**
 * Markdown-shaped links, `[label](url)`, found in one pass.
 *
 * A pattern such as `/\[([^\]]+)\]\(([^)]+)\)/g` is tried from every `[`: a long run of them
 * with no `]` after (or a `](` with no `)`) is read to its end again from each, quadratic in
 * the reply's length. Every `[` before the same `]` shares that `]`, so it is read once here,
 * and the links are the pattern's, leftmost first.
 */

type BracketLinkShape = {
  /** What opens and closes the address: `(` and `)`, or `$` and `$` for a model's `[a]$url$`. */
  urlOpen: string;
  urlClose: string;
  /** Neither part may cross a line break (`[^\]\n]`, `[^$\n]`). */
  oneLine?: boolean;
  /** An image, `![alt](src)`: the link opens on its `!`, and the alt text may be empty. */
  image?: boolean;
  /** The address may hold one level of brackets of its own, and may be empty
   * (`(?:[^()\n]|\([^()\n]*\))*`: a page such as `…/Foo_(bar)`, a mark's `check "A (B)"`). */
  nested?: boolean;
};

export type BracketLink = { index: number; end: number; label: string; url: string };

/**
 * The first link at or after `from`, as the pattern's `exec` with `lastIndex = from` finds it.
 * Right for any `from`; read in one pass when each call asks from the last link's `end` or further.
 */
export function bracketLinkFinder(text: string, shape: BracketLinkShape): (from: number) => BracketLink | null {
  const { urlOpen, urlClose, oneLine = false, image = false, nested = false } = shape;
  const n = text.length;
  const nextOf = (from: number, close: string) => {
    for (let k = from; k < n; k += 1) if (text[k] === close || (oneLine && text[k] === "\n")) return k;
    return n;
  };
  /** Where a nested address that starts at `start` ends: the `)` after it, or -1. */
  const nestedEnd = (start: number) => {
    let k = start;
    while (k < n && text[k] !== ")" && text[k] !== "\n") {
      if (text[k] !== "(") {
        k += 1;
        continue;
      }
      let close = k + 1;
      while (close < n && text[close] !== "(" && text[close] !== ")" && text[close] !== "\n") close += 1;
      if (text[close] !== ")") return -1;
      k = close + 1;
    }
    return text[k] === ")" ? k : -1;
  };
  // The first `]` (or line break) at or after `labelFrom`, and the first address close at or
  // after `urlFrom`: kept while the `[` being read lies between, so each character is read once.
  let labelFrom = 0;
  let labelEnd = -1;
  let urlFrom = 0;
  let urlEnd = -1;
  return (start: number) => {
    let from = start;
    for (;;) {
      const bracket = text.indexOf(image ? "![" : "[", from);
      if (bracket < 0) return null;
      const open = image ? bracket + 1 : bracket;
      if (labelEnd <= open || open + 1 < labelFrom) {
        labelFrom = open + 1;
        labelEnd = nextOf(labelFrom, "]");
      }
      if (labelEnd >= n) return null;
      if (text[labelEnd] !== "]" || (!image && labelEnd === open + 1)) {
        // A line break ends every label before it; an empty label, only its own `[`.
        from = text[labelEnd] === "]" ? open + 1 : labelEnd + 1;
        continue;
      }
      if (text[labelEnd + 1] === urlOpen) {
        const urlStart = labelEnd + 2;
        let close = -1;
        if (nested) close = nestedEnd(urlStart);
        else {
          if (urlEnd < urlStart || urlStart < urlFrom) {
            urlFrom = urlStart;
            urlEnd = nextOf(urlFrom, urlClose);
          }
          if (urlEnd < n && text[urlEnd] === urlClose && urlEnd > urlStart) close = urlEnd;
        }
        if (close >= 0) {
          return { index: bracket, end: close + 1, label: text.slice(open + 1, labelEnd), url: text.slice(urlStart, close) };
        }
      }
      // Every `[` before this `]` closes on it too, and fails as this one did.
      from = labelEnd + 1;
    }
  };
}

/** `text` with each link replaced by `replace(whole, label, url)`, as `text.replace(pattern, …)`. */
export function replaceBracketLinks(
  text: string,
  shape: BracketLinkShape,
  replace: (whole: string, label: string, url: string) => string,
): string {
  const next = bracketLinkFinder(text, shape);
  let out = "";
  let copied = 0;
  for (let link = next(0); link; link = next(link.end)) {
    out += text.slice(copied, link.index) + replace(text.slice(link.index, link.end), link.label, link.url);
    copied = link.end;
  }
  return out + text.slice(copied);
}
