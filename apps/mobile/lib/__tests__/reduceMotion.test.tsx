/**
 * The Reduce Motion setting is read asynchronously. A figure that autoplays
 * must be able to tell "not known yet" from "off", and once any screen has
 * read the setting, later mounts start from the real value.
 */
import { act, renderHook, waitFor } from "@testing-library/react-native";
import { AccessibilityInfo } from "react-native";

import { useReduceMotion, useReduceMotionSetting } from "@/lib/theme/reduceMotion";

describe("useReduceMotionSetting", () => {
  it("is unknown on the first mount, then remembered for every later one", async () => {
    jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockResolvedValue(true);

    const first: (boolean | null)[] = [];
    await renderHook(() => {
      const value = useReduceMotionSetting();
      first.push(value);
      return value;
    });
    expect(first[0]).toBeNull();
    await waitFor(() => expect(first.at(-1)).toBe(true));

    const later: (boolean | null)[] = [];
    await renderHook(() => {
      const value = useReduceMotionSetting();
      later.push(value);
      return value;
    });
    expect(later[0]).toBe(true);

    // The boolean hook keeps its old contract for everything else.
    const plain = await renderHook(() => useReduceMotion());
    expect(plain.result.current).toBe(true);
  });
});

describe("one OS reading for every reader", () => {
  it("asks once and listens once however many read it, and stops listening when none do", async () => {
    // The earlier case's spy is this one: its count starts here.
    const ask = jest.spyOn(AccessibilityInfo, "isReduceMotionEnabled").mockClear().mockResolvedValue(false);
    const remove = jest.fn();
    let tell: ((enabled: boolean) => void) | undefined;
    const listen = jest
      .spyOn(AccessibilityInfo, "addEventListener")
      .mockClear()
      .mockImplementation(((_event: string, handler: (enabled: boolean) => void) => {
        tell = handler;
        return { remove };
      }) as typeof AccessibilityInfo.addEventListener);

    const readers = [];
    for (let i = 0; i < 12; i += 1) readers.push(await renderHook(() => useReduceMotion()));
    expect(ask).toHaveBeenCalledTimes(1);
    expect(listen).toHaveBeenCalledTimes(1);

    // The OS says it changed: every reader has it.
    await act(async () => tell?.(true));
    expect(readers.every((reader) => reader.result.current)).toBe(true);

    for (const reader of readers) await reader.unmount();
    expect(remove).toHaveBeenCalledTimes(1);
    ask.mockRestore();
    listen.mockRestore();
  });
});
