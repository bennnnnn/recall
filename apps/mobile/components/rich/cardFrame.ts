import { StyleSheet } from "react-native";

import { PARAGRAPH_GAP } from "@/components/markdown/markdownContentStyles";
import type { Theme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";

/**
 * The frame of every card in a chat: white (`surface`, the raised grey in dark), one corner,
 * a hairline, and a block's gap under it (owner, 2026-12-25).
 */
export function cardFrame(t: Theme) {
  return {
    marginBottom: PARAGRAPH_GAP,
    borderRadius: Radius.card,
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: t.border,
    backgroundColor: t.surface,
  };
}
