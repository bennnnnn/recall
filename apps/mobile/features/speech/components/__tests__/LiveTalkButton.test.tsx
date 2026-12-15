import { act, fireEvent, render } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { ACCENTS } from "@/lib/theme/accent";
import { setAccentSnapshot } from "@/lib/theme/accentRuntime";
import { lightTheme } from "@/lib/theme/colors";

import { LiveTalkButton } from "../LiveTalkButton";

describe("LiveTalkButton", () => {
  afterEach(async () => {
    await act(async () => setAccentSnapshot("indigo"));
  });

  it("sits in a solid circle of their accent, the composer's main action (the owner, 2026-12-14)", async () => {
    const view = await render(<LiveTalkButton size={40} onPress={() => undefined} />);
    const circle = () => StyleSheet.flatten(view.getByTestId("live-talk-circle").props.style);
    expect(circle()).toMatchObject({
      width: 40,
      height: 40,
      borderRadius: 20,
      backgroundColor: ACCENTS.indigo.light.primary,
    });
    await act(async () => setAccentSnapshot("berry"));
    expect(circle().backgroundColor).toBe(ACCENTS.berry.light.primary);
  });

  /** The glyph's bars' fills, as the native SVG view gets them: opaque ARGB numbers. */
  const glyphInk = (view: Awaited<ReturnType<typeof render>>) =>
    (JSON.stringify(view.toJSON()).match(/"RNSVGRect","props":\{"fill":\{"type":0,"payload":(\d+)\}/g) ?? []).map(
      (bar) => Number(bar.match(/(\d+)\}$/)?.[1]),
    );
  const argb = (hex: string) => (0xff000000 | parseInt(hex.slice(1), 16)) >>> 0;

  it("draws its glyph in the accent's ink while live", async () => {
    const view = await render(<LiveTalkButton size={40} onPress={() => undefined} />);
    expect(glyphInk(view)).toHaveLength(4);
    expect(new Set(glyphInk(view))).toEqual(new Set([argb(lightTheme.onPrimary)]));
  });

  // Held as Send is held: a grey circle and tertiary ink, never a live-looking accent circle.
  it.each([
    ["offline (dimmed)", { dimmed: true }],
    ["a file still preparing (disabled)", { disabled: true }],
  ])("takes Send's held colours %s", async (_name, held) => {
    const view = await render(<LiveTalkButton size={40} onPress={() => undefined} {...held} />);
    const circle = StyleSheet.flatten(view.getByTestId("live-talk-circle").props.style);
    expect(circle.backgroundColor).toBe(lightTheme.border);
    // The colours say it is held, as Send's do: no fade on top.
    expect(StyleSheet.flatten(view.getByTestId("live-talk-button").props.style).opacity).toBeUndefined();
    expect(glyphInk(view)).toHaveLength(4);
    expect(new Set(glyphInk(view))).toEqual(new Set([argb(lightTheme.textTertiary)]));
  });

  it("starts live talk when tapped", async () => {
    const onPress = jest.fn();
    const view = await render(<LiveTalkButton size={40} onPress={onPress} />);
    fireEvent.press(view.getByTestId("live-talk-button"));
    expect(onPress).toHaveBeenCalledTimes(1);
  });
});
