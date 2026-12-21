/**
 * When the phone warns that it is short of memory, the app lets go of what it can rebuild:
 * the WebViews of blocks away from the screen, or on a chat another screen covers, and the memos of drawn maths, read fences,
 * laid-out replies and formula widths. Not the link previews: a few KB, and asked again in a
 * burst they pass the server's 20 a minute and show as plain links for five minutes. Never the user's data, drafts,
 * the session or anything kept on disk. What goes is read or drawn again when it is next
 * needed, a little slower once.
 *
 * React Native says a memory warning only on iOS (`RCTAppState`); Android sends none to
 * JavaScript, and its system trims the app's native caches itself. Decoded images are let go
 * by expo-image's own cache on the same warning (SDWebImage listens for it).
 */
import { AppState } from "react-native";

import { clearFenceScanMemo } from "@/lib/fence/scan";
import { clearDisplayDollarsMemo } from "@/lib/markdown/displayDollars";
import { clearSettledMarkdownMemo } from "@/lib/markdown/preprocessStream";
import { clearSvgMathCache } from "@/lib/math/svgMath";
import { releaseAwayInlineWebViews } from "@/lib/preview/webViewResidency";

/**
 * Lets go of every in-memory store that can be rebuilt. The formula widths are the maths
 * column's, a component: reached as sign-out reaches them, on first use, so `lib/` imports
 * no presentation module at launch.
 */
export async function relieveMemory(): Promise<void> {
  releaseAwayInlineWebViews();
  clearSvgMathCache();
  clearSettledMarkdownMemo();
  clearFenceScanMemo();
  clearDisplayDollarsMemo();
  const { clearFormulaWidthCache } = await import("@/components/rich/mathColumn");
  clearFormulaWidthCache();
}

/** Listens for the system's memory warnings for as long as the app runs; returns the stop. */
export function watchMemoryWarnings(): () => void {
  const subscription = AppState.addEventListener("memoryWarning", () => void relieveMemory());
  return () => subscription.remove();
}
