/**
 * Accent color — the one brand hue on buttons, selection, progress,
 * focus, the user's bubble tint and the first graph series. Indigo is the
 * default and keeps the palette in `lib/theme/colors.ts` exactly as it is.
 *
 * Every preset passes, in both schemes (checked in `lib/__tests__/accent.test.tsx`):
 * primary on the page ≥ 4.5:1 (selected text), onPrimary on primary
 * ≥ 4.5:1 (button labels), and the bubble text on userBubble ≥ 7:1.
 * Green and warm hues are welcome, but no preset may read as a status:
 * its primary stays a clear step (CIEDE2000 ≥ 12) from success, warning and
 * danger in both schemes, so a primary button never looks like a done check,
 * an overdue time or a warning. Green is a yellower, more vivid green than
 * success's jade; mocha is a muted brown, not
 * warning's orange.
 */

type AccentTones = {
  primary: string;
  /** Selected wells and soft fills. */
  primaryLight: string;
  /** Pressed state of a primary fill. */
  primaryDark: string;
  /** The user's chat bubble: the accent's light tint, a step stronger than the page (the owner, 2026-12-14). */
  userBubble: string;
  /** Ink on a primary fill. */
  onPrimary: string;
  /** The second graph series (and a scene's second body), when the default green sits too near this hue. */
  series2?: string;
  /** The third graph series (and a ray diagram's rays), when the default orange sits too near this hue. */
  series3?: string;
  /** The fourth graph series, when the default fuchsia sits too near this hue. */
  series4?: string;
};

type AccentPreset = { light: AccentTones; dark: AccentTones };

export const ACCENTS = {
  indigo: {
    light: {
      primary: "#4F56E5",
      primaryLight: "#EAEBFF",
      primaryDark: "#3E45C9",
      userBubble: "#EAEBFF",
      onPrimary: "#FFFFFF",
    },
    dark: {
      primary: "#B4B8FF",
      primaryLight: "#2A2D6A",
      primaryDark: "#9AA0F5",
      userBubble: "#2A2D6A",
      onPrimary: "#0F0F10",
    },
  },
  sapphire: {
    light: {
      primary: "#1661C3",
      primaryLight: "#E3EFFF",
      primaryDark: "#1352A6",
      userBubble: "#E3EFFF",
      onPrimary: "#FFFFFF",
    },
    dark: {
      primary: "#81B5F8",
      primaryLight: "#284162",
      primaryDark: "#64A4F6",
      userBubble: "#284162",
      onPrimary: "#0F0F10",
    },
  },
  ocean: {
    light: {
      primary: "#086A94",
      primaryLight: "#E3F7FF",
      primaryDark: "#075A7E",
      userBubble: "#E3F7FF",
      onPrimary: "#FFFFFF",
    },
    dark: {
      primary: "#53BEEC",
      primaryLight: "#1C3C4A",
      primaryDark: "#3CB5E9",
      userBubble: "#1C3C4A",
      onPrimary: "#0F0F10",
    },
  },
  green: {
    light: {
      primary: "#2A6C02",
      primaryLight: "#E2F3DD",
      primaryDark: "#215A00",
      userBubble: "#E2F3DD",
      onPrimary: "#FFFFFF",
      series2: "#0E7490",
    },
    dark: {
      primary: "#86DF65",
      primaryLight: "#264819",
      primaryDark: "#6DD144",
      userBubble: "#264819",
      onPrimary: "#0F0F10",
      series2: "#22D3EE",
    },
  },
  violet: {
    light: {
      primary: "#7426D9",
      primaryLight: "#EFE4FE",
      primaryDark: "#6320B8",
      userBubble: "#EFE4FE",
      onPrimary: "#FFFFFF",
      series4: "#0E7490",
    },
    dark: {
      primary: "#CAA1FF",
      primaryLight: "#412862",
      primaryDark: "#B780FF",
      userBubble: "#412862",
      onPrimary: "#0F0F10",
      series4: "#22D3EE",
    },
  },
  orchid: {
    light: {
      primary: "#A02CB1",
      primaryLight: "#F9E6FC",
      primaryDark: "#882596",
      userBubble: "#F9E6FC",
      onPrimary: "#FFFFFF",
      series4: "#0E7490",
    },
    dark: {
      primary: "#E992F6",
      primaryLight: "#5A2862",
      primaryDark: "#E375F4",
      userBubble: "#5A2862",
      onPrimary: "#0F0F10",
      series4: "#22D3EE",
    },
  },
  berry: {
    light: {
      primary: "#B52681",
      primaryLight: "#FDE5F4",
      primaryDark: "#9A206E",
      userBubble: "#FDE5F4",
      onPrimary: "#FFFFFF",
    },
    dark: {
      primary: "#F692D2",
      primaryLight: "#62284D",
      primaryDark: "#F475C6",
      userBubble: "#62284D",
      onPrimary: "#0F0F10",
    },
  },
  mocha: {
    light: {
      primary: "#7E5A42",
      primaryLight: "#FAEAE0",
      primaryDark: "#6B4B36",
      userBubble: "#FAEAE0",
      onPrimary: "#FFFFFF",
      series3: "#0E7490",
    },
    dark: {
      primary: "#D1B099",
      primaryLight: "#4F3B2E",
      primaryDark: "#C89F83",
      userBubble: "#4F3B2E",
      onPrimary: "#0F0F10",
      series3: "#22D3EE",
    },
  },
  graphite: {
    light: {
      primary: "#586479",
      primaryLight: "#ECF0F6",
      primaryDark: "#4B5567",
      userBubble: "#ECF0F6",
      onPrimary: "#FFFFFF",
    },
    dark: {
      primary: "#A9B3C3",
      primaryLight: "#3D434D",
      primaryDark: "#98A4B7",
      userBubble: "#3D434D",
      onPrimary: "#0F0F10",
    },
  },
} as const satisfies Record<string, AccentPreset>;

/** The accents offered in Settings, no two alike (the owner, 2026-12-29); the other presets only tint the plans page's icons. */
export const ACCENT_OPTIONS = ["indigo", "sapphire", "green", "orchid", "mocha", "graphite"] as const satisfies readonly (keyof typeof ACCENTS)[];

export type AccentPreference = (typeof ACCENT_OPTIONS)[number];

export const DEFAULT_ACCENT: AccentPreference = "indigo";

/** An accent no longer offered, saved on a phone: the nearest one that is. */
const NEAREST = new Map<string, AccentPreference>([["ocean", "sapphire"], ["violet", "indigo"], ["berry", "orchid"], ["pink", "orchid"]]);

export function normalizeAccentPreference(raw: string | null | undefined): AccentPreference {
  return ACCENT_OPTIONS.find((option) => option === raw) ?? NEAREST.get(raw ?? "") ?? DEFAULT_ACCENT;
}

/** The swatch a picker shows for a preset in the current scheme. */
export function accentSwatch(accent: AccentPreference, scheme: "light" | "dark"): string {
  return ACCENTS[accent][scheme].primary;
}
