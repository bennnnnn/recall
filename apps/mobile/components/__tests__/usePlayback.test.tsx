/**
 * The shared play/pause clock behind the physics scene and the trajectory
 * chart: when it starts by itself, when it goes round again, and that a
 * recycled list cell starts over.
 */
import { act, renderHook } from "@testing-library/react-native";
import { cancelAnimation, withRepeat, withTiming } from "react-native-reanimated";

import { LOOP_LAPS, usePlayback } from "@/components/rich/usePlayback";
import { clearPlayedFigures } from "@/lib/animationPlayback";

// Where the figure is: the chat list measures it; here the test says.
const mockPlace = { onScreen: true };
jest.mock("@/components/rich/useRichBlockPlace", () => ({
  useRichBlockPlace: () => ({ ref: { current: null }, measured: true, near: true, onScreen: mockPlace.onScreen }),
}));

// The reply the figure is drawn in: saved replies have the server's ids.
const SAVED = "1d2e3f40-0000-4000-8000-000000000001";
const mockReply = { id: SAVED as string | null };
jest.mock("@/components/rich/messageScope", () => ({
  useAssistantMessageId: () => mockReply.id,
}));

jest.mock("react-native-reanimated", () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- jest.mock factories cannot import
  const React = require("react");
  const id = (value: unknown) => value;
  return {
    __esModule: true,
    useSharedValue: (value: number) => React.useRef({ value }).current,
    withTiming: jest.fn((to: number) => to),
    withRepeat: jest.fn(id),
    withSequence: jest.fn(id),
    cancelAnimation: jest.fn(),
    runOnJS: (fn: (...args: unknown[]) => void) => fn,
    Easing: {
      linear: id,
      ease: id,
      sin: id,
      inOut: () => id,
      out: () => id,
      in: () => id,
    },
  };
});

const mockSetting = jest.fn<boolean | null, []>(() => false);
jest.mock("@/lib/theme/motion", () => ({
  ...jest.requireActual("@/lib/theme/motion"),
  useReduceMotionSetting: () => mockSetting(),
}));

// Low Power Mode or Battery Saver.
const mockPower = { low: false };
jest.mock("@/lib/power/lowPower", () => ({ useLowPower: () => mockPower.low }));

type Options = Parameters<typeof usePlayback>[0];

const BASE: Options = {
  duration: 4000,
  animated: true,
  autoplay: true,
  loop: false,
  resetKey: "scene-a",
};

beforeEach(() => {
  mockSetting.mockReturnValue(false);
  mockPower.low = false;
  mockPlace.onScreen = true;
  mockReply.id = SAVED;
  clearPlayedFigures();
  jest.mocked(cancelAnimation).mockClear();
  jest.mocked(withRepeat).mockClear();
  jest.mocked(withTiming).mockClear();
});

describe("usePlayback", () => {
  it("does not start until the Reduce Motion setting is known", async () => {
    mockSetting.mockReturnValue(null);
    const hook = await renderHook((options: Options) => usePlayback(options), {
      initialProps: BASE,
    });
    expect(hook.result.current.isPlaying).toBe(false);
    expect(hook.result.current.progress.value).toBe(0);

    mockSetting.mockReturnValue(false);
    await hook.rerender(BASE);
    expect(hook.result.current.isPlaying).toBe(true);
  });

  it("never starts by itself under Reduce Motion, but plays once when asked", async () => {
    mockSetting.mockReturnValue(true);
    const hook = await renderHook(() => usePlayback({ ...BASE, loop: true }));
    expect(hook.result.current.isPlaying).toBe(false);

    await act(() => hook.result.current.play());
    expect(hook.result.current.isPlaying).toBe(true);
    // A user who asked for one pass gets one pass, even of an orbit.
    expect(withRepeat).not.toHaveBeenCalled();
  });

  it("goes round a few times for periodic motion, then rests on Play", async () => {
    const hook = await renderHook(() => usePlayback({ ...BASE, loop: true }));
    // Never for ever: a looping figure kept drawing while the chat was covered.
    expect(withRepeat).toHaveBeenCalledWith(
      expect.anything(),
      LOOP_LAPS,
      false,
      expect.any(Function),
    );
    expect(hook.result.current.isPlaying).toBe(true);

    const [, , , onDone] = jest.mocked(withRepeat).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    expect(hook.result.current.isPlaying).toBe(false);
  });

  it("plays periodic motion once while the phone saves power, then rests on Play", async () => {
    mockPower.low = true;
    const hook = await renderHook(() => usePlayback({ ...BASE, loop: true }));
    expect(hook.result.current.isPlaying).toBe(true);
    expect(withRepeat).not.toHaveBeenCalled();
    const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    expect(hook.result.current.isPlaying).toBe(false);
    // Asked again, still one pass.
    await act(() => hook.result.current.play());
    expect(withRepeat).not.toHaveBeenCalled();
  });

  it("holds the end state otherwise, and shows Play again when it gets there", async () => {
    const hook = await renderHook(() => usePlayback(BASE));
    expect(withRepeat).not.toHaveBeenCalled();
    expect(hook.result.current.isPlaying).toBe(true);

    const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    expect(hook.result.current.isPlaying).toBe(false);
  });

  it("waits for the button when it is not meant to autoplay", async () => {
    const hook = await renderHook(() => usePlayback({ ...BASE, autoplay: false }));
    expect(hook.result.current.isPlaying).toBe(false);
    expect(withTiming).not.toHaveBeenCalled();
  });

  it("rewinds and stops when the content changes", async () => {
    const options = { ...BASE, autoplay: false };
    const hook = await renderHook((props: Options) => usePlayback(props), {
      initialProps: options,
    });
    await act(() => hook.result.current.play());
    expect(hook.result.current.progress.value).toBe(1);

    await hook.rerender({ ...options, resetKey: "scene-b" });
    expect(hook.result.current.isPlaying).toBe(false);
    expect(hook.result.current.progress.value).toBe(0);
  });

  it("rests a figure that builds itself finished under Reduce Motion, and replays it from the top", async () => {
    mockSetting.mockReturnValue(true);
    const hook = await renderHook(() => usePlayback({ ...BASE, restAtEnd: true }));
    expect(hook.result.current.isPlaying).toBe(false);
    expect(hook.result.current.progress.value).toBe(1);

    jest.mocked(withTiming).mockClear();
    await act(() => hook.result.current.play());
    expect(hook.result.current.isPlaying).toBe(true);
    // From the start, at the full pass's pace.
    expect(jest.mocked(withTiming).mock.calls.at(-1)?.[1]).toMatchObject({ duration: 4000 });
  });

  it("keeps a built figure empty while the setting is unknown, rather than flash it finished", async () => {
    mockSetting.mockReturnValue(null);
    const hook = await renderHook(() => usePlayback({ ...BASE, restAtEnd: true }));
    expect(hook.result.current.progress.value).toBe(0);
    expect(hook.result.current.isPlaying).toBe(false);
  });

  it("waits off screen, and plays when it is first seen", async () => {
    mockPlace.onScreen = false;
    const hook = await renderHook((options: Options) => usePlayback(options), { initialProps: BASE });
    expect(withTiming).not.toHaveBeenCalled();

    mockPlace.onScreen = true;
    await hook.rerender(BASE);
    expect(withTiming).toHaveBeenCalledTimes(1);
    expect(hook.result.current.isPlaying).toBe(true);
  });

  it("holds where it is off screen, or under another screen, and goes on from there", async () => {
    const hook = await renderHook((options: Options) => usePlayback(options), { initialProps: BASE });
    // Halfway through on the UI thread.
    hook.result.current.progress.value = 0.5;
    jest.mocked(withTiming).mockClear();
    // Only the hold may stop it from here: the mount's own calls do not count.
    jest.mocked(cancelAnimation).mockClear();

    mockPlace.onScreen = false;
    await hook.rerender(BASE);
    expect(cancelAnimation).toHaveBeenCalled();
    expect(withTiming).not.toHaveBeenCalled();
    // Still meant to play: the button shows Pause, not Play.
    expect(hook.result.current.isPlaying).toBe(true);
    expect(hook.result.current.progress.value).toBe(0.5);

    mockPlace.onScreen = true;
    await hook.rerender(BASE);
    // The other half, at the same pace.
    expect(jest.mocked(withTiming).mock.calls.at(-1)?.[1]).toMatchObject({ duration: 2000 });
  });

  it("does not play a figure again that was played through, and replays it on Play", async () => {
    const first = await renderHook(() => usePlayback(BASE));
    const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    await first.unmount();
    jest.mocked(withTiming).mockClear();

    // The row scrolled back into the list, or the chat opened again.
    const again = await renderHook(() => usePlayback(BASE));
    expect(again.result.current.isPlaying).toBe(false);
    expect(again.result.current.progress.value).toBe(1);
    expect(withTiming).not.toHaveBeenCalled();

    await act(() => again.result.current.play());
    expect(again.result.current.isPlaying).toBe(true);
    expect(jest.mocked(withTiming).mock.calls.at(-1)?.[1]).toMatchObject({ duration: 4000 });

    // Another figure still plays by itself.
    jest.mocked(withTiming).mockClear();
    const other = await renderHook(() => usePlayback({ ...BASE, resetKey: "scene-b" }));
    expect(other.result.current.isPlaying).toBe(true);
    expect(withTiming).toHaveBeenCalledTimes(1);
  });

  it("does not count a figure paused before its end as played through", async () => {
    const first = await renderHook(() => usePlayback(BASE));
    await act(() => first.result.current.pause());
    await first.unmount();

    const again = await renderHook(() => usePlayback(BASE));
    expect(again.result.current.isPlaying).toBe(true);
  });

  it("does not count a loop cut short, off screen, as played through", async () => {
    const options = { ...BASE, loop: true };
    const first = await renderHook(() => usePlayback(options));
    const [, , , onDone] = jest.mocked(withRepeat).mock.calls.at(-1)!;
    // Cancelled when it left the screen: Reanimated calls back unfinished.
    await act(() => onDone?.(false));
    await first.unmount();

    const again = await renderHook(() => usePlayback(options));
    expect(again.result.current.isPlaying).toBe(true);
  });

  it("keeps the laps a loop has left across a hold off screen, never more than it had", async () => {
    let now = 1_000_000;
    const clock = jest.spyOn(Date, "now").mockImplementation(() => now);
    const options = { ...BASE, loop: true };
    const hook = await renderHook((props: Options) => usePlayback(props), { initialProps: options });
    expect(jest.mocked(withRepeat).mock.calls.at(-1)?.[1]).toBe(LOOP_LAPS);

    // Off screen a lap and a half after its first lap: two of its three laps are run.
    now += 4000 + 6000;
    mockPlace.onScreen = false;
    await hook.rerender(options);
    jest.mocked(withRepeat).mockClear();
    mockPlace.onScreen = true;
    await hook.rerender(options);
    expect(jest.mocked(withRepeat).mock.calls.at(-1)?.[1]).toBe(1);

    // Off again past its last lap: it only finishes the lap it is in.
    now += 60_000;
    mockPlace.onScreen = false;
    await hook.rerender(options);
    jest.mocked(withRepeat).mockClear();
    jest.mocked(withTiming).mockClear();
    mockPlace.onScreen = true;
    await hook.rerender(options);
    expect(withRepeat).not.toHaveBeenCalled();
    expect(withTiming).toHaveBeenCalledTimes(1);

    // Play, after Pause, counts its laps afresh.
    await act(() => hook.result.current.pause());
    await act(() => hook.result.current.play());
    expect(jest.mocked(withRepeat).mock.calls.at(-1)?.[1]).toBe(LOOP_LAPS);
    clock.mockRestore();
  });

  it("plays a regenerated reply's figure, or the same scene in another chat, though this one played through", async () => {
    const first = await renderHook(() => usePlayback(BASE));
    const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    await first.unmount();

    mockReply.id = "1d2e3f40-0000-4000-8000-000000000002";
    const other = await renderHook(() => usePlayback(BASE));
    expect(other.result.current.isPlaying).toBe(true);
  });

  it("does not remember a figure that played through while its reply was still streaming", async () => {
    mockReply.id = "streaming";
    const first = await renderHook(() => usePlayback(BASE));
    const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    await first.unmount();

    // The next reply streams under the same id: its figure plays.
    const next = await renderHook(() => usePlayback(BASE));
    expect(next.result.current.isPlaying).toBe(true);
  });

  // Review of #3169: a stopped reply kept as `streamed-…`, and live talk's growing row, have
  // ids about to change; remembered, each took a slot of the kept figures for nothing.
  it.each(["streamed-1766300000000", "local-live-assistant-turn-1"])(
    "does not remember a figure in a reply not saved yet (%s)",
    async (id) => {
      mockReply.id = id;
      const first = await renderHook(() => usePlayback(BASE));
      const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
      await act(() => onDone?.(true));
      await first.unmount();
      const next = await renderHook(() => usePlayback(BASE));
      expect(next.result.current.isPlaying).toBe(true);
    },
  );

  // Review of #3165: a shared chat's page draws its figures outside any reply, so with no
  // viewport each played through at mount, seen or not, and the next shared chat showed the
  // same server-drawn scene finished.
  it("does not remember a figure drawn outside a reply", async () => {
    mockReply.id = null;
    const first = await renderHook(() => usePlayback(BASE));
    const [, , onDone] = jest.mocked(withTiming).mock.calls.at(-1)!;
    await act(() => onDone?.(true));
    await first.unmount();

    const next = await renderHook(() => usePlayback(BASE));
    expect(next.result.current.isPlaying).toBe(true);
  });
});
