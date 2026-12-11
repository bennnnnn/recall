import * as Clipboard from "expo-clipboard";
import { Platform } from "react-native";

type ClipboardWithImage = typeof Clipboard & {
  hasImageAsync?: () => Promise<boolean>;
};

/**
 * Puts `text` on the clipboard: every write goes through here (a copy control with its check
 * and haptic is `useCopyText`). Rejects when the system refuses it.
 */
export async function copyToClipboard(text: string): Promise<void> {
  await Clipboard.setStringAsync(text);
}

/**
 * The system says "Copied" itself: Android 13 (API 33) and later show their own clipboard
 * popup on every copy, so an app toast saying the same was a second popup, grey beside the
 * system's black one (owner, 2026-12-10). A toast that tells more (no mail app, paste into
 * Gmail) still shows.
 */
export function systemConfirmsCopy(): boolean {
  return Platform.OS === "android" && Number(Platform.Version) >= 33;
}

/** The clipboard's text handed to `paste`, when there is any (the math pad's Paste key). */
export function pasteClipboardText(paste: (text: string) => unknown): void {
  void Clipboard.getStringAsync().then((text) => {
    if (text) void paste(text);
  });
}

/** True when the clipboard is an image with no usable text layer. */
export async function clipboardIsImageOnly(): Promise<boolean> {
  try {
    const clip = Clipboard as ClipboardWithImage;
    if (typeof clip.hasImageAsync !== "function") return false;
    const hasImage = await clip.hasImageAsync();
    if (!hasImage) return false;
    const text = (await Clipboard.getStringAsync()).trim();
    return text.length === 0;
  } catch {
    return false;
  }
}
