/**
 * Shared spacing scale (4pt base). Prefer these over one-off 6/10/14 mixes
 * for the same layout role. Lint holds every style outside the domain graphics
 * (`RAW_DESIGN_VALUES_ALLOWED` in eslint.config.js) to these; 0, 1 and 2 stay raw hairlines.
 */
export const Space = {
  /** 4 — hair gaps, icon hit padding */
  xxs: 4,
  /** 8 — tight stacks, compact padding */
  xs: 8,
  /** 12 — control padding, list gaps */
  sm: 12,
  /** 16 — screen gutters, card padding */
  md: 16,
  /** 20 — home inset, denser section gap */
  gutter: 20,
  /** 24 — section / sheet horizontal inset */
  lg: 24,
  /** 32 — large hero / empty-state breathing room */
  xl: 32,
  /** 44 — minimum interactive target (WCAG 2.5.5 / Apple HIG) */
  minTouch: 44,
} as const;

/**
 * The widest the chat column reads: on an iPad a reply ran the whole 1,300-point width, a line
 * too long to follow (iPad pass, 2026-12-11). A phone is narrower, so nothing changes there.
 */
export const READING_COLUMN = 760;

/** The extra side inset that centres a `READING_COLUMN`-wide column in `windowWidth`. */
export function readingColumnInset(windowWidth: number): number {
  return Math.max(0, Math.round((windowWidth - READING_COLUMN) / 2));
}

/** The width a reply lays out in: the window, at most a `READING_COLUMN`. */
export function readingWidth(windowWidth: number): number {
  // From the inset, so the rows and the content measure one column (review of #3014).
  return windowWidth - 2 * readingColumnInset(windowWidth);
}

