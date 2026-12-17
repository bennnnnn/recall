import { type Theme, withAlpha } from "@/lib/theme/colors";

/**
 * The ink of the action row under a chat message (copy, read aloud, thumbs, regenerate): a step
 * lighter than secondary text, never under 3:1 on the page (`themeContrast.test.tsx`).
 */
export function messageActionInk(theme: Theme): string {
  return withAlpha(theme.textSecondary, 0.8);
}
