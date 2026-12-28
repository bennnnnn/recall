/**
 * Where a draft still waits for an input that has no box of its own: what ∫, ∑, ∏, lim and
 * d/dx work on, the two sides of a limit's arrow, and the value a lone ° or ′ marks. The
 * preview draws an empty box there; the draft's text is not changed by it.
 */
import type { DraftNode } from "@/lib/math/keyboard/draftNodes";
import { endsOnValue } from "@/lib/math/keyboard/lastValue";

/** An empty box drawn at `start`, with nothing of the draft under it. */
export type HintNode = { kind: "hint"; start: number; end: number };
export type DrawnNode = DraftNode | HintNode;

/** ∫, ∬, ∭, ∮, lim, ∑ and ∏, before any bounds. */
export const OPERATOR_SIGN_SOURCE = String.raw`\\(?:i{1,3}nt|oint|lim|sum|prod)(?![A-Za-z])`;
const OPERATOR_SIGN = new RegExp(String.raw`${OPERATOR_SIGN_SOURCE}\s*`, "g");
const POWER = String.raw`(?:\^(?:\{[^{}]*\}|\d))?`;
/** `\frac{d}{dx}`, `\frac{d^{2}}{dx^{2}}`, `\frac{\partial}{\partial x}`, `\frac{d}{d{}}`: not yet of anything. */
const DERIVATIVE_SIGN = new RegExp(
  String.raw`^\\frac\{(d|\\partial)\s*${POWER}\}\{\1\s*(?:[A-Za-z]|\{[A-Za-z]?\})${POWER}\}$`,
);
const MARK_ALONE = /^\s*\\(?:circ|prime)\s*$/;
const LIMIT_BOX = /\\lim\s*_\{$/;

/** Just after the operator that ends `nodes[i]`, its bounds passed, and any others in its text. */
function operatorEnds(text: string, nodes: DraftNode[], i: number): number[] {
  const node = nodes[i]!;
  if (node.kind === "frac") return DERIVATIVE_SIGN.test(text.slice(node.start, node.end)) ? [node.end] : [];
  if (node.kind !== "text") return [];
  return [...text.slice(node.start, node.end).matchAll(OPERATOR_SIGN)].map((sign) => {
    let end = node.start + sign.index + sign[0].length;
    if (end !== node.end) return end;
    for (let k = i + 1; nodes[k]?.kind === "script"; k += 1) end = nodes[k]!.end;
    return end;
  });
}

/** The places in `text` from `from` to `to`, a draft or one box of it read as `nodes`, that wait for an input. */
export function inputHints(text: string, nodes: DraftNode[], from: number, to: number): number[] {
  const hints = new Set<number>();
  nodes.forEach((node, i) => {
    for (const end of operatorEnds(text, nodes, i)) {
      if (end === to || text[end] === "$") hints.add(end);
    }
    if (node.kind !== "script" || node.mark !== "^") return;
    const mark = text.slice(node.body.open + 1, node.body.close);
    if (MARK_ALONE.test(mark) && !endsOnValue(text, node.start)) hints.add(node.start);
  });
  if (LIMIT_BOX.test(text.slice(0, from))) {
    const inner = text.slice(from, to);
    if (/^\s*\\to(?![A-Za-z])/.test(inner)) hints.add(from);
    if (/\\to\s*$/.test(inner)) hints.add(to);
  }
  return [...hints].sort((a, b) => a - b);
}

/** `nodes` with an empty box at each of `hints`, a run of text cut where one stands inside it. */
export function withInputHints(nodes: DraftNode[], hints: number[]): DrawnNode[] {
  if (hints.length === 0) return nodes;
  const out: DrawnNode[] = [];
  const waiting = [...hints];
  const place = () => {
    const at = waiting.shift()!;
    out.push({ kind: "hint", start: at, end: at });
  };
  for (const node of nodes) {
    while (waiting.length > 0 && waiting[0]! <= node.start) place();
    let rest = node;
    while (rest.kind === "text" && waiting.length > 0 && waiting[0]! < rest.end) {
      const at = waiting[0]!;
      out.push({ ...rest, end: at });
      place();
      rest = { kind: "text", start: at, end: rest.end };
    }
    out.push(rest);
  }
  while (waiting.length > 0) place();
  return out;
}
