/**
 * The edge swipe on Android opened the drawer and snapped it shut (Galaxy S23, 2026-11-07).
 * Logged on the phone: the finger landed at x≈6, the first move claimed the drag and marked
 * the drawer open, and the next move decided again, saw it open, and failed the active
 * gesture. Android cancels a failed active gesture; iOS ignores it. A claimed drag stays
 * claimed.
 */
import { act, render } from "@testing-library/react-native";
import type { ReactNode } from "react";

import { isDrawerOpenGlobal, openDrawer } from "@/features/chat/drawer/drawer";
import { drawerHeld, keepTouchFromDrawer } from "@/features/chat/drawer/heldTouch";
import { DrawerShell } from "@/features/chat/drawer/DrawerShell";

type Handlers = {
  onBegin: (event: { absoluteX: number; absoluteY: number }) => void;
  onTouchesMove: (
    event: { changedTouches: { absoluteX: number; absoluteY: number }[] },
    manager: { activate: () => void; fail: () => void },
  ) => void;
  onEnd: (event: { translationX: number; velocityX: number }, success: boolean) => void;
  onStart: (event: object) => void;
  onFinalize: (event: object, success: boolean) => void;
  onUpdate: (event: { translationX: number }) => void;
};

const captured: { gesture?: { handlers: Handlers } } = {};

// A Pan builder that keeps its callbacks, so the test can drive them as the gesture system would.
jest.mock("react-native-gesture-handler", () => {
  const recordingPan = () => {
    const handlers: Record<string, unknown> = {};
    const builder: Record<string, unknown> = { handlers };
    const chain: Record<string, unknown> = new Proxy(builder, {
      get: (target, prop: string) => {
        if (prop in target) return target[prop];
        return (fn: unknown) => {
          if (prop.startsWith("on")) handlers[prop] = fn;
          return chain;
        };
      },
    });
    return chain;
  };
  return {
    Gesture: { Pan: recordingPan },
    GestureDetector: ({ gesture, children }: { gesture: { handlers: Handlers }; children: ReactNode }) => {
      captured.gesture = gesture;
      return children;
    },
  };
});
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
jest.mock("@/features/chat/drawer/ConversationList", () => ({ ConversationList: () => null }));

const move = (x: number) => ({ changedTouches: [{ absoluteX: x, absoluteY: 400 }] });

it("keeps a claimed edge swipe active when the next move sees the drawer it just opened", async () => {
  await render(<DrawerShell>{null}</DrawerShell>);
  const handlers = captured.gesture!.handlers;
  const manager = { activate: jest.fn(), fail: jest.fn() };

  handlers.onBegin({ absoluteX: 6, absoluteY: 400 });
  handlers.onTouchesMove(move(18), manager); // dx 12: past the 10 pt dead zone, from the edge
  expect(manager.activate).toHaveBeenCalledTimes(1);

  handlers.onStart({}); // the drag starts: the drawer is marked open
  handlers.onTouchesMove(move(24), manager); // dx 18: under the panel-drag distance
  handlers.onTouchesMove(move(60), manager);

  expect(manager.fail).not.toHaveBeenCalled();
});

// Review of #3276: holding a left-edge maths key and sliding to a choice opened the drawer.
it("leaves the slide of a held key to the key, and only that touch", async () => {
  await render(<DrawerShell>{null}</DrawerShell>);
  const handlers = captured.gesture!.handlers;
  const manager = { activate: jest.fn(), fail: jest.fn() };
  handlers.onBegin({ absoluteX: 6, absoluteY: 400 });
  keepTouchFromDrawer();
  handlers.onTouchesMove(move(40), manager);
  expect(manager.activate).not.toHaveBeenCalled();
  expect(manager.fail).toHaveBeenCalledTimes(1);
  // The next swipe opens it, however long it took to start.
  handlers.onBegin({ absoluteX: 6, absoluteY: 400 });
  handlers.onTouchesMove(move(40), manager);
  expect(manager.activate).toHaveBeenCalledTimes(1);
});

it("stays shut under a live talk call, and opens again after it", async () => {
  await render(<DrawerShell>{null}</DrawerShell>);
  const handlers = captured.gesture!.handlers;
  const swipe = () => {
    const manager = { activate: jest.fn(), fail: jest.fn() };
    handlers.onBegin({ absoluteX: 6, absoluteY: 400 });
    handlers.onTouchesMove(move(40), manager);
    return manager.activate.mock.calls.length;
  };
  await act(async () => drawerHeld.set(true));
  expect(swipe()).toBe(0);
  await act(async () => drawerHeld.set(false));
  expect(swipe()).toBe(1);
});

it("still lets a tap or a vertical scroll go to what is under it", async () => {
  await render(<DrawerShell>{null}</DrawerShell>);
  const handlers = captured.gesture!.handlers;
  const manager = { activate: jest.fn(), fail: jest.fn() };

  handlers.onBegin({ absoluteX: 6, absoluteY: 400 });
  handlers.onTouchesMove({ changedTouches: [{ absoluteX: 8, absoluteY: 440 }] }, manager);

  expect(manager.activate).not.toHaveBeenCalled();
  expect(manager.fail).toHaveBeenCalledTimes(1);
});

it("waits through short leftward moves before claiming and settling a panel drag", async () => {
  await render(<DrawerShell>{null}</DrawerShell>);
  await act(async () => openDrawer());
  const handlers = captured.gesture!.handlers;
  const manager = { activate: jest.fn(), fail: jest.fn() };
  handlers.onBegin({ absoluteX: 150, absoluteY: 400 });
  for (const dx of [5, 11, 23]) handlers.onTouchesMove(move(150 - dx), manager);
  expect(manager.activate).not.toHaveBeenCalled();
  handlers.onTouchesMove(move(125), manager);
  expect(manager.fail).not.toHaveBeenCalled();
  expect(manager.activate).toHaveBeenCalledTimes(1);
  handlers.onStart({});
  await act(async () => handlers.onEnd({ translationX: -100, velocityX: -900 }, true));
  expect(isDrawerOpenGlobal()).toBe(false);
});

// Review of #3163: a cancelled drag settles once, where it was left, in onFinalize, never from
// its end event's fling as well.
it.each([
  ["barely moved", -10, true],
  ["dragged most of the way shut", -10_000, false],
])("settles a cancelled panel drag by where it was left (%s), not by its fling", async (_, dx, open) => {
  await render(<DrawerShell>{null}</DrawerShell>);
  await act(async () => openDrawer());
  const handlers = captured.gesture!.handlers;
  const manager = { activate: jest.fn(), fail: jest.fn() };
  handlers.onBegin({ absoluteX: 150, absoluteY: 400 });
  handlers.onTouchesMove(move(110), manager);
  expect(manager.activate).toHaveBeenCalledTimes(1);
  handlers.onStart({});
  handlers.onUpdate({ translationX: dx });
  // The system cancels the drag mid-fling, a fling that would close the drawer if it counted.
  await act(async () => handlers.onEnd({ translationX: dx, velocityX: -900 }, false));
  expect(isDrawerOpenGlobal()).toBe(true);
  await act(async () => handlers.onFinalize({}, false));
  expect(isDrawerOpenGlobal()).toBe(open);
});

// Review of #3163: a released swipe starts settling on the UI thread, in `onEnd` itself; React
// hears of it afterwards, through `runOnJS`, which here waits as the JS thread would.
it("starts settling a released swipe before the JS thread hears of it", async () => {
  const reanimated = jest.requireMock<Record<string, unknown>>("react-native-reanimated");
  const queued: (() => void)[] = [];
  const runOnJS = jest.spyOn(reanimated as { runOnJS: (fn: (...a: unknown[]) => void) => unknown }, "runOnJS")
    .mockImplementation((fn) => (...args: unknown[]) => { queued.push(() => fn(...args)); });
  const spring = jest.spyOn(reanimated as { withSpring: (x: number) => number }, "withSpring");
  try {
    await render(<DrawerShell>{null}</DrawerShell>);
    const handlers = captured.gesture!.handlers;
    const manager = { activate: jest.fn(), fail: jest.fn() };
    handlers.onBegin({ absoluteX: 6, absoluteY: 400 });
    handlers.onTouchesMove(move(18), manager);
    handlers.onStart({});
    handlers.onUpdate({ translationX: 120 });
    spring.mockClear();
    handlers.onEnd({ translationX: 120, velocityX: 2000 }, true);
    // The panel is already springing open; the drawer's React state has not moved yet.
    expect(spring).toHaveBeenCalledWith(0, expect.anything());
    expect(isDrawerOpenGlobal()).toBe(false);
    await act(async () => { queued.splice(0).forEach((call) => call()); });
    expect(isDrawerOpenGlobal()).toBe(true);
  } finally {
    runOnJS.mockRestore();
    spring.mockRestore();
  }
});
