import {
  extractInsertedDelta,
  MATH_GLYPH_RE,
  PASTE_GROWTH_MIN,
  pastedDeltaLooksLikeMath,
  shouldProbeClipboardForImagePaste,
} from "@/lib/math/keyboard/pasteNormalize";

describe("extractInsertedDelta", () => {
  it("ignores short typing bursts", () => {
    expect(extractInsertedDelta("ab", "abc")).toBeNull();
    expect("x".repeat(PASTE_GROWTH_MIN - 1).length).toBeLessThan(PASTE_GROWTH_MIN);
  });
});

describe("MATH_GLYPH_RE covers server _UNICODE_OP_SUBS", () => {
  it("detects math operator glyphs parse.py rewrites, not prose dashes", () => {
    // Keep in sync with apps/api/app/services/math_service/parse.py _UNICODE_OP_SUBS.
    // En/em dashes are rewritten only after other math evidence — they must
    // not make `wait—what?` look like a formula.
    const serverOpGlyphs = ["×", "⋅", "·", "∗", "÷", "∕", "⁄", "−", "π", "∞"];
    for (const glyph of serverOpGlyphs) {
      expect(MATH_GLYPH_RE.test(glyph)).toBe(true);
    }
    expect(MATH_GLYPH_RE.test("–")).toBe(false);
    expect(MATH_GLYPH_RE.test("—")).toBe(false);
  });

  it("does not wrap short prose that only contains an em dash", () => {
    expect(pastedDeltaLooksLikeMath("wait—what?")).toBe(false);
  });
});

describe("shouldProbeClipboardForImagePaste", () => {
  it("does not probe ordinary typing or autocorrect", () => {
    expect(shouldProbeClipboardForImagePaste("because")).toBe(false);
    expect(shouldProbeClipboardForImagePaste(" world")).toBe(false);
    expect(shouldProbeClipboardForImagePaste("he quick")).toBe(false);
    expect(shouldProbeClipboardForImagePaste("x=")).toBe(false);
  });

  it("probes a math-glyph paste or a large insert", () => {
    expect(shouldProbeClipboardForImagePaste("√16+x=20")).toBe(true);
    expect(shouldProbeClipboardForImagePaste("a".repeat(40))).toBe(true);
  });
});
