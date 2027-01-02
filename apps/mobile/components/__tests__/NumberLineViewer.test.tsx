import { fireEvent, render, screen } from "@testing-library/react-native";
import * as Reanimated from "react-native-reanimated";

import { FunctionGraphBlock } from "@/components/rich/FunctionGraphBlock";

// Drive the registered callbacks directly in Jest, which has no native gesture thread.
type Event = Record<string, number>;
type Handlers = Record<string, (event: Event) => void>;
const mockGestures: Record<string, Handlers> = {};
jest.mock("react-native-gesture-handler", () => {
  const { View, Pressable } = jest.requireActual("react-native");
  const capture = (name: string) => () => {
    const callbacks: Handlers = {};
    mockGestures[name] = callbacks;
    const chain = {
      maxPointers: () => chain,
      numberOfTaps: () => chain,
      onStart: (fn: Handlers[string]) => { callbacks.start = fn; return chain; },
      onUpdate: (fn: Handlers[string]) => { callbacks.update = fn; return chain; },
      onEnd: (fn: Handlers[string]) => { callbacks.end = fn; return chain; },
    };
    return chain;
  };
  return {
    Gesture: { Pinch: capture("pinch"), Pan: capture("pan"), Tap: capture("tap"), Race: jest.fn() },
    GestureDetector: ({ children }: { children: React.ReactNode }) => children,
    GestureHandlerRootView: View,
    Pressable,
  };
});

afterEach(() => { jest.restoreAllMocks(); });

it("fits, bounds and resets a number line on gesture, resize and reopen", async () => {
  const styles = jest.spyOn(Reanimated, "useAnimatedStyle");
  jest.spyOn(Reanimated, "useDerivedValue").mockImplementation(
    (read) => ({ get value() { return read(); } }) as ReturnType<typeof Reanimated.useDerivedValue>,
  );
  const content = JSON.stringify({
    type: "number_line", expr: "x > 3",
    intervals: [{ start: 3, end: null, start_inclusive: false, end_inclusive: false }],
  });
  await render(<FunctionGraphBlock content={content} />);
  const open = async () => {
    await fireEvent.press(screen.getByTestId("graph-expand"));
    const viewer = screen.getByTestId("static-graph-viewer");
    const layout = { nativeEvent: { layout: { width: 200, height: 100 } } };
    await fireEvent(viewer, "layout", layout);
    await fireEvent(viewer.children[0] as typeof viewer, "layout", {
      nativeEvent: { layout: { width: 400, height: 200 } },
    });
    return viewer;
  };
  const expectView = (x: number, y: number, scale: number) => {
    expect(styles.mock.calls.at(-1)![0]()).toEqual({
      transform: [{ translateX: x }, { translateY: y }, { scale }],
    });
  };
  const page = await open();
  expectView(0, 0, 0.5);
  const { pinch, pan, tap } = mockGestures;
  pinch.start({});
  pinch.update({ scale: 99, focalX: 100, focalY: 50 });
  expectView(0, 0, 2.5);
  pan.start({});
  pan.update({ translationX: 5000, translationY: -5000 });
  expectView(400, -200, 2.5);
  tap.end({ x: 50, y: 50 });
  expectView(0, 0, 0.5);
  pinch.start({});
  pinch.update({ scale: 0.1, focalX: 100, focalY: 50 });
  expectView(0, 0, 0.5);
  tap.end({ x: 50, y: 50 });
  expectView(50, 0, 1);
  await fireEvent(page, "layout", { nativeEvent: { layout: { width: 400, height: 200 } } });
  expectView(0, 0, 1);
  tap.end({ x: 50, y: 50 });
  await fireEvent.press(screen.getByTestId("graph-close"));
  expect(screen.queryByTestId("static-graph-viewer")).toBeNull();
  await open();
  expectView(0, 0, 0.5);
});
