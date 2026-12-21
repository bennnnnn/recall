/**
 * Where a rich block is, as the chat list tells it: measured when the list moves, never
 * on screen while the list is not seen, and always on screen with no list around it.
 */
import type { ReactNode } from "react";
import { act, renderHook } from "@testing-library/react-native";
import type { HostInstance } from "react-native";

import { useRichViewport } from "@/features/chat/hooks/useRichViewport";
import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { useRichBlockPlace } from "@/components/rich/useRichBlockPlace";
import { createListenerSet } from "@/lib/listenerSet";
import { RichViewportContext, type RichViewport } from "@/lib/richViewport";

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

describe("useRichBlockPlace", () => {
  it("is on screen with no list around it", async () => {
    const hook = await renderHook(() => useRichBlockPlace());
    expect(hook.result.current).toMatchObject({ near: true, onScreen: true });
  });

  it("follows the list as it moves", async () => {
    const moves = createListenerSet();
    const where = { top: 5000 };
    const hook = await renderHook(() => useRichBlockPlace(), {
      wrapper: inList({ subscribe: moves.subscribe, active: true }),
    });
    hook.result.current.ref.current = fakeNode(where);
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ near: false, onScreen: false });

    where.top = 100;
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ near: true, onScreen: true });
  });

  it("is off screen while the list is not seen", async () => {
    const moves = createListenerSet();
    const hook = await renderHook(() => useRichBlockPlace(), {
      wrapper: inList({ subscribe: moves.subscribe, active: false }),
    });
    hook.result.current.ref.current = fakeNode({ top: 100 });
    await act(() => moves.emit());
    expect(hook.result.current).toMatchObject({ near: true, onScreen: false });
  });
});

describe("useRichViewport", () => {
  const onScroll = jest.fn();

  it("is seen while its screen is focused and nothing covers it", async () => {
    const hook = await renderHook(({ covered }: { covered: boolean }) => useRichViewport(onScroll, covered), {
      initialProps: { covered: false },
    });
    expect(hook.result.current.viewport.active).toBe(true);
    await hook.rerender({ covered: true });
    expect(hook.result.current.viewport.active).toBe(false);
  });

  it("is not seen while another screen is over the chat", async () => {
    const hook = await renderHook(() => useRichViewport(onScroll, false), {
      wrapper: ({ children }: { children: ReactNode }) => (
        <PictureScreenActive.Provider value={false}>{children}</PictureScreenActive.Provider>
      ),
    });
    expect(hook.result.current.viewport.active).toBe(false);
  });

  it("measures the blocks as the list scrolls, and passes the scroll on", async () => {
    const hook = await renderHook(() => useRichViewport(onScroll, false));
    const listener = jest.fn();
    hook.result.current.viewport.subscribe(listener);
    const event = { nativeEvent: {} } as Parameters<typeof hook.result.current.onScroll>[0];
    hook.result.current.onScroll(event);
    expect(listener).toHaveBeenCalledTimes(1);
    expect(onScroll).toHaveBeenCalledWith(event);
  });
});
