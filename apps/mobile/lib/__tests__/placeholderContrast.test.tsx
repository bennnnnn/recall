/**
 * A field's placeholder is text a reader reads (WCAG 1.4.3), so it meets 4.5:1 like any
 * other: on every plane a field sits on, the chat composer's pill included, in both schemes
 * and with every accent. Every field draws it in the one ink, `theme.placeholder`.
 */
import { themeFor } from "@/lib/theme/colors";

import { AA, contrastRatio, SCHEME_ACCENTS } from "./support/contrast";
import { appFiles, isTest, readSource, relative } from "./support/sourceFiles";

describe("placeholder ink", () => {
  it.each(SCHEME_ACCENTS)("is AA on every plane a field sits on (%s, %s)", (scheme, accent) => {
    const theme = themeFor(scheme, accent);
    const planes = {
      bg: theme.bg,
      surface: theme.surface,
      surfaceAlt: theme.surfaceAlt,
      settingsSurface: theme.settingsSurface,
      elevated: theme.elevated,
      control: theme.control,
      composerBg: theme.composerBg,
      inputBg: theme.inputBg,
    };
    const failing = Object.entries(planes)
      .map(([plane, color]) => ({ plane, ratio: contrastRatio(theme.placeholder, color) }))
      .filter(({ ratio }) => ratio < AA);
    expect(failing).toEqual([]);
  });

  it("is the only ink a field's placeholder is drawn in", () => {
    const others = appFiles()
      .filter((file) => !isTest(file))
      .flatMap((file) =>
        [...readSource(file).matchAll(/placeholderTextColor=\{([^}]*)\}/g)]
          .filter(([, ink]) => !/\.placeholder$/.test(ink!.trim()))
          .map(([match]) => `${relative(file)}: ${match}`),
      );
    expect(others).toEqual([]);
  });
});
