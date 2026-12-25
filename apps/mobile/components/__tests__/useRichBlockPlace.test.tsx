/**
 * Where a rich block is, as the chat list tells it: measured when the list moves or lays
 * out, never on screen while the list is not seen, always on screen with no list around it,
 * and nothing at all until it has been measured.
 */
import type { ReactNode } from "react";
import { act, renderHook } from "@testing-library/react-native";
import { AppState, type AppStateStatus, type HostInstance } from "react-native";

import { useRichViewport } from "@/features/chat/hooks/useRichViewport";
import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import { createListenerSet } from "@/lib/listenerSet";
import { RichViewportContext, type RichViewport, type WindowBand } from "@/lib/richViewport";

function fakeNode(place: { top: number }): HostInstance {
  return {
    measureInWindow: (callback: (x: number, y: number, width: number, height: number) => void) =>
      callback(0, place.top, 300, 200),
  } as unknown as HostInstance;
}

function inList(viewport: RichViewport) {
  return function InList({ children }: { children: ReactNode }) {
    return <RichViewportContext.Provider value={viewport}>{children}</RichViewportContext.Provider>;
  };
}

function list(active: boolean, seen: WindowBand | null = null, shown = active) {
  const moves = createListenerSet();
  return { moves, viewport: { subscribe: moves.subscribe, seen: () => seen, active, shown } };
}

describe("useRichBlockPlace", () => {
  it("is on screen with no list around it", async () => {
    const hook = await renderHook(() => useRichBlockPlace());
    expect(hook.result.current).toMatchObject({ measured: true, near: true, onScreen: true });
  });

  it("says nothing of where it is until it has been measured", async () => {
    const { viewport } = list(true);
    const hook = await renderHook(() => useRichBlockPlace(), { wrapper: inList(viewport) });
    expect(hook.result.current).toMatchObject({ measured: false, near: false, onScreen: false });
  });

  it("follows the list as it moves", async () => {
    const { moves, viewport } = list(true);
    const where = { top: 5000 };
    const hook = await renderHook(() => useRichBlockPlace(), { wrapper: inList(viewport) });
    hook.result.current.ref.current = fakeNode(where);
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ measured: true, near: false, onScreen: false });

    where.top = 100;
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ near: true, onScreen: true, covered: false });
  });

  it("is not seen behind the composer: only the band the list shows counts", async () => {
    const { moves, viewport } = list(true, { top: 100, bottom: 600 });
    const hook = await renderHook(() => useRichBlockPlace(), { wrapper: inList(viewport) });
    hook.result.current.ref.current = fakeNode({ top: 650 });
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ near: true, onScreen: false });
  });

  it("is off screen while the list is not seen", async () => {
    const { moves, viewport } = list(false);
    const hook = await renderHook(() => useRichBlockPlace(), { wrapper: inList(viewport) });
    hook.result.current.ref.current = fakeNode({ top: 100 });
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ near: true, onScreen: false, covered: true });
  });

  it("is close under a system prompt, which leaves the app on screen, not under another screen", async () => {
    const close = async (shown: boolean, top = 100) => {
      const { moves, viewport } = list(false, null, shown);
      const hook = await renderHook(() => useRichBlockPlace(), { wrapper: inList(viewport) });
      hook.result.current.ref.current = fakeNode({ top });
      await act(() => moves.emit());
      return hook.result.current;
    };
    expect(await close(true)).toMatchObject({ close: true, onScreen: false });
    expect(await close(false)).toMatchObject({ close: false, onScreen: false });
    // Scrolled well away.
    expect(await close(true, 5000)).toMatchObject({ close: false });
  });
});

describe("useRichViewport", () => {
  it("stays shown while the app is inactive (Control Centre, a system prompt)", async () => {
    const states: ((state: AppStateStatus) => void)[] = [];
    const listen = jest.spyOn(AppState, "addEventListener").mockImplementation((_type, listener) => {
      states.push(listener as (state: AppStateStatus) => void);
      return { remove: () => {} } as ReturnType<typeof AppState.addEventListener>;
    });
    const hook = await renderHook(() => useRichViewport({ onScroll }, false, INSET));
    await act(async () => states.forEach((change) => change("inactive")));
    expect(hook.result.current.viewport).toMatchObject({ active: false, shown: true });
    listen.mockRestore();
  });

  const onScroll = jest.fn();
  const INSET = { top: 0, bottom: 0 };

  it("is seen while its screen is focused and nothing covers it", async () => {
    const hook = await renderHook(({ covered }: { covered: boolean }) => useRichViewport({ onScroll }, covered, INSET), {
      initialProps: { covered: false },
    });
    expect(hook.result.current.viewport.active).toBe(true);
    await hook.rerender({ covered: true });
    expect(hook.result.current.viewport.active).toBe(false);
  });

  it("is not seen while another screen is over the chat", async () => {
    const hook = await renderHook(() => useRichViewport({ onScroll }, false, INSET), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <PictureScreenActive.Provider value={false}>{children}</PictureScreenActive.Provider>
      ),
    });
    expect(hook.result.current.viewport.active).toBe(false);
  });

  it("measures the blocks when the list scrolls or lays out, and passes each event on", async () => {
    jest.useFakeTimers();
    const onContentSizeChange = jest.fn();
    const onLayoutCommit = jest.fn();
    const hook = await renderHook(() => useRichViewport({ onScroll, onContentSizeChange, onLayoutCommit }, false, INSET));
    const listener = jest.fn();
    hook.result.current.viewport.subscribe(listener);
    const { list: handlers } = hook.result.current;

    const event = { nativeEvent: {} } as Parameters<typeof handlers.onScroll>[0];
    handlers.onScroll(event);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(onScroll).toHaveBeenCalledWith(event);

    // A card above expanding, or a reply growing, with no scroll at all.
    jest.advanceTimersByTime(1000);
    handlers.onContentSizeChange(320, 2400);
    expect(listener).toHaveBeenCalledTimes(2);
    expect(onContentSizeChange).toHaveBeenCalledWith(320, 2400);

    jest.advanceTimersByTime(1000);
    handlers.onLayoutCommit();
    expect(listener).toHaveBeenCalledTimes(3);
    expect(onLayoutCommit).toHaveBeenCalled();
    jest.useRealTimers();
  });

  it("knows the band it shows: its area less its header and composer", async () => {
    jest.useFakeTimers();
    const hook = await renderHook(() => useRichViewport({ onScroll }, false, { top: 60, bottom: 90 }));
    hook.result.current.areaRef.current = {
      measureInWindow: (callback: (x: number, y: number, width: number, height: number) => void) =>
        callback(0, 40, 400, 700),
    } as unknown as HostInstance;
    expect(hook.result.current.viewport.seen()).toBeNull();
    hook.result.current.moved();
    expect(hook.result.current.viewport.seen()).toEqual({ top: 100, bottom: 650 });
    jest.useRealTimers();
  });
});
