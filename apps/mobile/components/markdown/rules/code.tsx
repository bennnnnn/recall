import { InlineCode } from "@/components/markdown/InlineCode";
import {
  inPlainBlockquote,
  inTableCell,
  parentHasType,
} from "@/components/markdown/markdownAstHelpers";
import type { MdTableStyles, StyleMap } from "@/components/markdown/markdownContentStyles";
import { Type } from "@/lib/theme/type";

const HEADING_SIZES = {
  heading1: Type.h1.fontSize,
  heading2: Type.h2.fontSize,
  heading3: Type.h3.fontSize,
  heading4: Type.h4.fontSize,
  heading5: Type.h5.fontSize,
  heading6: Type.h6.fontSize,
} as const;

/** Inline code in a heading of `type` (`heading3`): the heading's size in the body's 14:16
 * ratio, not a fixed 14. */
export function headingCodeFontSize(type: keyof typeof HEADING_SIZES): number {
  return Math.round((HEADING_SIZES[type] * Type.secondary.fontSize) / Type.body.fontSize);
}

function headingCodeSize(parent: unknown): { fontSize: number } | null {
  for (const type of Object.keys(HEADING_SIZES) as (keyof typeof HEADING_SIZES)[]) {
    if (parentHasType(parent, type)) return { fontSize: headingCodeFontSize(type) };
  }
  return null;
}

export function codeRules(mdTable: MdTableStyles, mdCodeInline: object) {
  return {
    code_inline: (
      node: { key: string; content: string },
      _children: unknown,
      parent: unknown,
      styles: StyleMap,
    ) => (
      <InlineCode
        key={node.key}
        style={[
          mdCodeInline,
          inTableCell(parent) && mdTable.cellCode,
          headingCodeSize(parent),
          inPlainBlockquote(parent) && styles.quoteText,
        ]}
      >
        {node.content}
      </InlineCode>
    ),
  };
}
