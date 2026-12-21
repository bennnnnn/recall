/**
 * An inline WebView block holds its WebView only while it is near the screen or among
 * the few most recently near: one scrolled far away shows its placeholder, and loads
 * again when it comes back.
 */
import { act, renderHook } from "@testing-library/react-native";

import { useInlineWebView } from "@/components/rich/useInlineWebView";
import { resetWebViewMountQueueForTest } from "@/lib/preview/webViewMountQueue";
import { resetInlineWebViewsForTest } from "@/lib/preview/webViewResidency";

// Each block's place, by the order it rendered in: the chat list measures it; here the test says.
const mockNear: boolean[] = [];
let mockRendering = 0;
jest.mock("@/components/rich/useRichBlockPlace", () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- jest.mock factories cannot import
  const React = require("react");
  return {
    useRichBlockPlace: () => {
      const [index] = React.useState(() => mockRendering++);
      return { ref: { current: null }, near: mockNear[index], onScreen: mockNear[index] };
    },
  };
});

beforeEach(() => {
  resetInlineWebViewsForTest();
  resetWebViewMountQueueForTest();
  mockNear.length = 0;
  mockRendering = 0;
});

async function mountBlocks(count: number) {
  const blocks = [];
  for (let i = 0; i < count; i += 1) {
    mockNear.push(true);
    const block = await renderHook(() => useInlineWebView(true));
    // Loaded: its load slot goes to the next block.
    await act(() => block.result.current.onLoaded());
    blocks.push(block);
  }
  return blocks;
}

describe("useInlineWebView", () => {
  it("lets the block that left the screen longest ago go, and loads it again when it is back", async () => {
    const blocks = await mountBlocks(4);
    expect(blocks.map((b) => b.result.current.canMount)).toEqual([true, true, true, true]);

    // Scrolled down: the first three leave the screen, one by one. Three WebViews in all
    // stay, the one near and the two that left it last.
    for (let i = 0; i < 3; i += 1) {
      mockNear[i] = false;
      await blocks[i].rerender({});
    }
    expect(blocks.map((b) => b.result.current.canMount)).toEqual([false, true, true, true]);

    // A fifth block comes into view: the next one longest gone lets its WebView go.
    const [fifth] = await mountBlocks(1);
    expect(fifth.result.current.canMount).toBe(true);
    expect(blocks.map((b) => b.result.current.canMount)).toEqual([false, false, true, true]);

    // Back up to the first: it mounts again.
    mockNear[0] = true;
    await blocks[0].rerender({});
    expect(blocks[0].result.current.canMount).toBe(true);
  });

  it("never mounts a block that is not going to draw in a WebView", async () => {
    mockNear.push(true);
    const block = await renderHook(() => useInlineWebView(false));
    expect(block.result.current.canMount).toBe(false);
  });
});
