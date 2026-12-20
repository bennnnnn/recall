import { renderHook } from "@testing-library/react-native";

import { useKeyboardInset } from "@/features/chat/hooks/useKeyboardInset";

jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));

// The keyboard's frame is read when the style is built: each render reads the height set here.
jest.mock("react-native-reanimated", () => {
  const React = jest.requireActual("react") as typeof import("react");
  const keyboard = { state: { value: 0 }, height: { value: 0 } };
  const id = <T,>(value: T) => value;
  return {
    __esModule: true,
    runOnJS: id,
    useAnimatedKeyboard: () => keyboard,
    useAnimatedStyle: (factory: () => object) => factory(),
    useAnimatedReaction: () => undefined,
    useSharedValue: <T,>(value: T) => React.useRef({ value }).current,
    useDerivedValue: <T,>(factory: () => T) => ({
      get value() {
        return factory();
      },
    }),
    mockKeyboard: keyboard,
  };
});

const { mockKeyboard } = jest.requireMock("react-native-reanimated") as {
  mockKeyboard: { state: { value: number }; height: { value: number } };
};

// Review of 2026-12-20: the composer sat on the raw keyboard height with no pad, so while the
// keyboard was lower than the home indicator (a close's last frames) it sank into that strip
// and then jumped up by the pad. Its pill's bottom edge is the pad or the keyboard, whichever
// is higher, on every frame.
it.each([
  [0, { bottom: 0, paddingBottom: 34 }],
  [1, { bottom: 0, paddingBottom: 34 }],
  [17, { bottom: 0, paddingBottom: 34 }],
  [34, { bottom: 0, paddingBottom: 34 }],
  [336, { bottom: 302, paddingBottom: 34 }],
])("puts the composer on its pad or the keyboard (keyboard %p)", async (height, style) => {
  mockKeyboard.height.value = height;
  const { result } = await renderHook(() => useKeyboardInset({ idleBottomPad: 34 }));
  expect(result.current.composerKeyboard.style).toEqual(style);
  expect(result.current.composerKeyboard.lift.value).toBe(style.bottom);
});
