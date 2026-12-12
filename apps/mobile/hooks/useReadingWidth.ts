import { useWindowDimensions } from "react-native";

import { readingColumnInset, readingWidth } from "@/lib/theme/space";

/**
 * The width a reply's content lays out in: the window on a phone, the chat's reading column on
 * a tablet (`READING_COLUMN`). A figure, table or formula sized to the whole window ran past the
 * column's edge on an iPad, cut off (review of #3014). A full-screen view (a preview, the graph
 * explorer) keeps the window's own size.
 */
export function useReadingWidth(): number {
  return readingWidth(useWindowDimensions().width);
}

/**
 * Left and right for a banner placed over the chat (an error, the quota nudge), `gutter` from
 * the edge of the reading column: on a tablet it sits over the centred composer, not the
 * whole window (review of #3014).
 */
export function useReadingSides(gutter: number): { left: number; right: number } {
  const side = gutter + readingColumnInset(useWindowDimensions().width);
  return { left: side, right: side };
}

