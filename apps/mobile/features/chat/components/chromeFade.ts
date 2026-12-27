import { withAlpha, type Theme } from "@/lib/theme/colors";

/** Extra height below chrome so list content fades out gradually (matches drawer). */
export const CHROME_FADE_EXTRA = 40;

export const TOP_CHROME_FADE_LOCATIONS = [0, 0.25, 0.5, 0.78, 1] as const;
export const BOTTOM_CHROME_FADE_LOCATIONS = [0, 0.35, 0.72, 1] as const;

// theme.bg is a solid hex in both palettes, so one alpha curve (via
// withAlpha) works identically for light and dark — no isDark branch needed.
export function topChromeFadeColors(theme: Theme): readonly string[] {
  return [
    theme.bg,
    withAlpha(theme.bg, 0.98),
    withAlpha(theme.bg, 0.82),
    withAlpha(theme.bg, 0.45),
    withAlpha(theme.bg, 0),
  ];
}

export function bottomChromeFadeColors(theme: Theme): readonly string[] {
  return [
    withAlpha(theme.bg, 0),
    withAlpha(theme.bg, 0.45),
    withAlpha(theme.bg, 0.82),
    theme.bg,
  ];
}

export const COMPOSER_GAP_FADE_LOCATIONS = [0, 1] as const;

/** The composer's home-indicator gap: washed out at both ends. A clear stop left a sharp
 * line directly under the pill. */
export function composerGapFadeColors(bg: string): [string, string] {
  return [withAlpha(bg, 0.92), bg];
}

/** The veil's last stretch, where it goes from half to clear. */
const DRAWER_FADE_TAIL = 12;

/**
 * Drawer header veil. Solid through the status bar, then dissolves across the Raylem row so
 * titles blur as they slide underneath. It is clear by the row's bottom: any lower and To-do,
 * resting right under it, reads fainter than Library (the owner, 2026-12-27).
 */
export function drawerHeaderFade(
  theme: Theme,
  solidUntil: number,
  headerBottom: number,
): {
  colors: readonly [string, string, string, string];
  locations: readonly [number, number, number, number];
} {
  return {
    locations: [0, solidUntil / headerBottom, 1 - DRAWER_FADE_TAIL / headerBottom, 1],
    colors: [
      theme.bg,
      theme.bg,
      withAlpha(theme.bg, 0.5),
      withAlpha(theme.bg, 0),
    ],
  };
}
