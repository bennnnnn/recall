import { useMemo } from "react";
import { type StyleProp, useWindowDimensions, type ViewStyle } from "react-native";

import { readingColumnInset } from "@/lib/theme/space";

/** The extra side inset that keeps the chat to its reading column on a tablet (`READING_COLUMN`). */
export function useReadingColumnInset(): number {
  return readingColumnInset(useWindowDimensions().width);
}

/**
 * `base` padded into the reading column, on top of its own `gutter`. `active` false keeps it
 * full width: the maths keypad spans the screen, as a keyboard does. A phone is unchanged.
 */
export function useReadingColumnStyle(
  base: StyleProp<ViewStyle>,
  gutter: number,
  active: boolean,
): StyleProp<ViewStyle> {
  const inset = useReadingColumnInset();
  return useMemo(
    () => (active && inset ? [base, { paddingHorizontal: gutter + inset }] : base),
    [base, gutter, active, inset],
  );
}

/**
 * The message list's content style: its insets, and on a tablet its reading column. Memoized:
 * an inline style object re-laid FlashList out on every parent render, every composer
 * keystroke included; it changes only with the insets.
 */
export function useListContentStyle(
  base: StyleProp<ViewStyle>,
  top: number,
  bottom: number,
): StyleProp<ViewStyle> {
  const inset = useReadingColumnInset();
  return useMemo(
    () => [base, { paddingTop: top, paddingBottom: bottom, paddingHorizontal: inset }],
    [base, top, bottom, inset],
  );
}

