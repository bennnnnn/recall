/**
 * Assistant Markdown presentation, the contract the API applies before a
 * reply is saved (apps/api/app/modules/chat/presentation.py).
 * A list item's stray members are nested, REPL transcripts become code, then
 * boundaries, then one reasoning state per calculation row. docs/fixtures/presentation_cases.json holds both sides to
 * the same output.
 *
 * The phone presents only what the server has not: the text still streaming.
 * Every saved row was presented by the server before it was saved.
 */

import { layoutLabelLines } from "@/lib/markdown/labelLines";
import { layoutCalculations } from "@/lib/markdown/calculationLayout";
import { repairInlineTokenBoundaries } from "@/lib/markdown/inlineBoundaries";
import { displayDollarPairEnd, displayDollarsMayOpen } from "@/lib/markdown/displayDollars";
import { readInlineCodeSpan } from "@/lib/markdown/inlineCode";
import { readInlineMathSpan, startsPriceRange } from "@/lib/markdown/inlineMath";
import { breaksBefore, separateLeadLines } from "@/lib/markdown/leadLines";
import { nestMemberLines } from "@/lib/markdown/memberLines";
import { isRuleUnderText } from "@/lib/markdown/ruleLines";
import { codeNotation } from "@/lib/markdown/notationSpans";
import { fenceReplTranscripts } from "@/lib/markdown/replTranscript";
import { holdBackPendingTableHeader } from "@/lib/markdown/streamTableHold";
import { normalizeImplicitMath } from "@/lib/math/normalizeImplicit";
import { currencyDollarAt } from "@/lib/math/proseDollars";
import { unfinishedFormulaAt } from "@/lib/math/streaming";

/** `workedAbove`: the text is a later part of a worked reply (`separateLeadLines`). */
export function presentAssistantMarkdown(text: string, workedAbove = false): string {
  if (!text) return text;
  return layoutCalculations(
    repairInlineTokenBoundaries(
      separateLeadLines(codeNotation(fenceReplTranscripts(nestMemberLines(text))), workedAbove),
    ),
  );
}

/** Index of an unclosed `$`, `$$`, `\(`, or `\[`, or null when every opener closed.
 * A dollar inside inline code is code, and an open `$` cannot close past a
 * code span, so it is a lone dollar. */
function openMathStart(prose: string): number | null {
  let inline = false;
  let paren = false;
  let bracket = false;
  let openAt = -1;
  let i = 0;
  while (i < prose.length) {
    if (prose[i] === "`" && !paren && !bracket) {
      const codeEnd = readInlineCodeSpan(prose, i);
      if (codeEnd != null) {
        inline = false;
        openAt = -1;
        i = codeEnd;
        continue;
      }
    }
    if (prose.startsWith("$$", i) && !inline && !paren && !bracket) {
      // `$$` as every reader reads it (displayDollars.ts): a closed formula is whole, one
      // that may still open waits, and a price tier ("$$–$$$", "Cafe – $$.") opens nothing.
      const end = displayDollarPairEnd(prose, i);
      // Nothing before it is open, so it is where the open maths starts.
      if (end == null && displayDollarsMayOpen(prose, i)) return i;
      let next = end ?? i;
      while (end == null && prose[next] === "$") next += 1;
      i = next;
      continue;
    }
    if (prose.startsWith("$$", i)) {
      // Inside another formula: its text.
      i += 2;
      continue;
    }
    const pair = prose.startsWith("\\(", i)
      ? "paren"
      : prose.startsWith("\\)", i)
        ? "paren-close"
        : prose.startsWith("\\[", i)
          ? "bracket"
          : prose.startsWith("\\]", i)
            ? "bracket-close"
            : null;
    if (pair === "paren" && !inline && !paren && !bracket) {
      paren = true;
      openAt = i;
      i += 2;
      continue;
    }
    if (pair === "paren-close" && paren) {
      paren = false;
      openAt = -1;
      i += 2;
      continue;
    }
    if (pair === "bracket" && !inline && !paren && !bracket) {
      bracket = true;
      openAt = i;
      i += 2;
      continue;
    }
    if (pair === "bracket-close" && bracket) {
      bracket = false;
      openAt = -1;
      i += 2;
      continue;
    }
    if (prose[i] === "$" && !paren && !bracket) {
      if (inline) {
        inline = false;
        openAt = -1;
      } else {
        // A formula the renderer reads is whole, and a price it pairs with
        // nothing opens nothing: "It costs $5, and $4! = 24$." holds no open
        // dollar. An unclosed formula after a price still waits.
        const span = readInlineMathSpan(prose, i);
        if (span) {
          i = span.end;
          continue;
        }
        // A price range ("$–$$") opens nothing either.
        if ((!currencyDollarAt(prose, i) && !startsPriceRange(prose, i)) || unfinishedFormulaAt(prose, i)) {
          inline = true;
          openAt = i;
        }
      }
    }
    i += 1;
  }
  return inline || paren || bracket ? openAt : null;
}

/** Same island wrap the settled preprocess uses, outside fences and finished
 * `\(...\)` / `\[...\]` / `$$` spans. Wrapping a line that is already inside
 * those delimiters inserts a second `$` and clips the formula. An opener
 * that has not closed yet stays raw so a later token can finish it. */
function presentStreamProse(prose: string, presented: boolean, workedAbove: boolean): string {
  if (!prose) return prose;
  const openAt = openMathStart(prose);
  const head = openAt == null ? prose : prose.slice(0, openAt);
  const open = openAt == null ? "" : prose.slice(openAt);
  const present = presented
    ? layoutCalculations
    : (text: string) => presentAssistantMarkdown(text, workedAbove);
  // Notation becomes code before the maths wrap can read "(=O)" as maths.
  const wrapped = head
    ? present(normalizeImplicitMath(codeNotation(head)))
    : "";
  return wrapped + open;
}

/**
 * Repair a streaming tail without scanning an open fence body, and hold back a
 * table header still waiting for its delimiter row. `workedAbove`: the reply
 * before the tail is worked; `above`: the closed text's last line, the line above the
 * tail's first, which a heading there starts its own paragraph under (`breaksBefore`,
 * b12 2026-11-13). `presented`
 * text is the server's saved reply, still in stream layout while its row
 * settles: as in the settled preprocess, its prose stays as saved and only the
 * maths rows the wrap builds are laid out, so settling does not move it.
 */
export function presentStreamTail(
  tail: string,
  presented = false,
  workedAbove = false,
  above = "",
): string {
  if (!tail) return tail;
  const first = tail.split("\n", 1)[0]!;
  // Dashes under the closed text's last line are a rule, as `dashesAreRules` makes them once
  // they close: streamed, the working above them showed as a heading until the next line.
  const rule = isRuleUnderText(above, first);
  const gap = rule || (!presented && breaksBefore(above, first, workedAbove)) ? "\n" : "";
  return gap + presentOpenTail(tail, presented, workedAbove);
}

function presentOpenTail(tail: string, presented: boolean, workedAbove: boolean): string {
  const fenceAt = tail.indexOf("```");
  const tildeAt = tail.indexOf("~~~");
  const fence =
    fenceAt === -1
      ? tildeAt
      : tildeAt === -1
        ? fenceAt
        : Math.min(fenceAt, tildeAt);
  // A label streams as it settles, its text under it from its first letter (labelLines.ts).
  const prose = (text: string) => layoutLabelLines(presentStreamProse(text, presented, workedAbove));
  if (fence === -1) return prose(holdBackPendingTableHeader(tail));
  if (fence === 0) return tail;
  return prose(tail.slice(0, fence)) + tail.slice(fence);
}
