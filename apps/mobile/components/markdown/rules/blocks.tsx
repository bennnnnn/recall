import { ReactNode } from "react";
import { StyleSheet, View } from "react-native";

import { LinkPreviewCard } from "@/components/markdown/LinkPreviewCard";
import { renderBlockquote } from "@/components/markdown/blockquoteRender";
import { useReplyStreaming } from "@/components/markdown/ReplyStreaming";
import { splitStreamCaret } from "@/components/markdown/StreamingCursor";
import {
  type AstNode,
  astText,
  astTextWithBreaks,
  detectStandaloneLink,
  inTableCell,
  inTableHeader,
  parentHasType,
} from "@/components/markdown/markdownAstHelpers";
import type {
  MdMathStyles,
  MdTableStyles,
  StyleMap,
} from "@/components/markdown/markdownContentStyles";
import { wrapInlineChildren } from "@/components/markdown/rules/inline";
import { formulaLinesIndent, MathColumn } from "@/components/rich/mathColumn";
import { lessonStepParts, renderLessonStep } from "@/components/markdown/rules/lesson";
import {
  followsSolution,
  renderWorkoutPart,
  renderWorkoutSection,
  workoutPartParts,
  workoutSectionParts,
} from "@/components/markdown/rules/workout";
import { mathSizeOf } from "@/components/markdown/rules/textWithMath";
import { mathRunLineHeight } from "@/lib/math/text";
import type { Theme } from "@/lib/theme/colors";

/**
 * A paragraph that is one link: its preview card once the reply has settled.
 * While it streams the link may still be growing, so it is drawn as text.
 */
function StandaloneLink({ url, text }: { url: string; text: ReactNode }) {
  const streaming = useReplyStreaming();
  return streaming ? <>{text}</> : <LinkPreviewCard url={url} />;
}

/** One formula alone on its line, with at most the punctuation that ends it. */
const FORMULA_LINE = /^\$[^$\n]+\$[.,;:]?$/;

const PLAIN_KIDS = new Set(["text", "textgroup", "softbreak", "hardbreak"]);

function plainKids(node: AstNode): boolean {
  return (node.children ?? []).every((kid) => PLAIN_KIDS.has(kid.type ?? "") && plainKids(kid));
}

/**
 * A paragraph of formulas alone, one per line ("### 2. Divide by a" then "$x^2 + … = 0$"):
 * working, so it starts in the column a worked solution's lines do (November 2026). A
 * bold formula is a highlighted line, not working; the streaming caret is not part of it.
 */
function formulaLines(node: AstNode): string[] | null {
  if (!plainKids(node)) return null;
  const lines = splitStreamCaret(astTextWithBreaks(node))
    .text.split("\n")
    .map((line) => line.trim())
    .filter(Boolean);
  if (lines.length === 0 || !lines.every((line) => FORMULA_LINE.test(line))) return null;
  return lines.map((line) => line.slice(1, line.lastIndexOf("$")));
}

/** The paragraph's left padding: the working column's indent (none in a compact reply). */
function workIndentOf(styles: StyleMap): number {
  const indent = (StyleSheet.flatten(styles.workIndent) as { paddingLeft?: unknown } | undefined)?.paddingLeft;
  return typeof indent === "number" ? indent : 0;
}

export function blockRules(t: Theme, mdTable: MdTableStyles, mdMath: MdMathStyles) {
  const paragraphBody = (
    node: AstNode,
    children: ReactNode,
    parent: unknown,
    styles: StyleMap,
  ): ReactNode => {
    if (inTableCell(parent)) {
      // Table cell paragraphs need the same mathRunLineHeight treatment as
      // body paragraphs — without it, a stacked \frac / \sqrt View inside
      // the cell's Text gets clipped to the cell's default lineHeight.
      const cellRaw = astText(node);
      const cellRunHeight = mathRunLineHeight(cellRaw);
      return wrapInlineChildren(
        node,
        children,
        [
          mdTable.cellText,
          inTableHeader(parent) && mdTable.headerText,
          cellRunHeight != null && { lineHeight: cellRunHeight },
        ],
        mdMath.inlineWrap,
      );
    }
    const section = workoutSectionParts(node, followsSolution(node, parent));
    if (section) {
      return renderWorkoutSection(node.key, section, styles, t);
    }
    const part = workoutPartParts(node);
    if (part) {
      return renderWorkoutPart(node.key, part, styles, t);
    }
    const step = lessonStepParts(node);
    if (step) {
      return renderLessonStep(node.key, step, styles, t);
    }
    // Prose-only paragraphs stay a single Text so "An **open circle**"
    // wraps as one run. Stacked frac/sqrt must leave that Text — iOS
    // sizes a View-in-Text as 0×0 and paints the numerator over the
    // previous line. Do not use `styles.paragraph` — mergeStyle copies
    // the library's flexDirection/flexWrap/width onto that key.
    const raw = astText(node);
    const runHeight = mathRunLineHeight(raw);
    // A loose list's paragraph: the item gap separates items, not a block gap.
    const inListItem = parentHasType(parent, "list_item");
    const formulas = inListItem || parentHasType(parent, "blockquote") ? null : formulaLines(node);
    // A long formula takes the indent's room before it scrolls (``formulaLinesIndent``).
    const inset = formulas ? formulaLinesIndent(formulas, workIndentOf(styles), mathSizeOf(styles.body)) : 0;
    const paragraph = wrapInlineChildren(
      node,
      children,
      [
        styles.body,
        styles.text,
        styles.paragraphRun,
        inListItem && styles.listParagraph,
        runHeight != null && { lineHeight: runHeight },
      ],
      [mdMath.inlineWrap, styles.paragraphRun, inListItem && styles.listParagraph],
    );
    // The indent is a View's padding, never the Text's: on Android a paragraph Text with
    // its own left padding was measured 1 px wide, so a formula alone on its line was
    // invisible (S23, 2026-11-10: "120 m ÷ 20 s = 6 m/s" above its answer).
    return inset > 0 ? (
      <MathColumn key={node.key} inset={inset}>
        <View testID="md-working-paragraph" style={[blockStyles.working, { paddingLeft: inset }]}>
          {paragraph}
        </View>
      </MathColumn>
    ) : (
      paragraph
    );
  };
  return {
    blockquote: (node: AstNode, children: ReactNode) => renderBlockquote(node, children),
    paragraph: (
      node: AstNode,
      children: ReactNode,
      parent: unknown,
      styles: StyleMap,
    ) => {
      const body = paragraphBody(node, children, parent, styles);
      const url = detectStandaloneLink(node);
      return url ? <StandaloneLink key={node.key} url={url} text={body} /> : body;
    },
  };
}

const blockStyles = StyleSheet.create({
  // The reply's full width, whatever its parent aligns: the paragraph inside wraps in it.
  working: { alignSelf: "stretch" },
});
