/**
 * An inline WebView block holds its WebView only while it is near the screen or among
 * the few most recently near: one scrolled far away shows its placeholder, and loads
 * again when it comes back.
 */
import { act, renderHook } from "@testing-library/react-native";

import { useInlineWebView } from "@/components/rich/useInlineWebView";
import { resetWebViewMountQueueForTest } from "@/lib/preview/webViewMountQueue";
import { releaseAwayInlineWebViews, resetInlineWebViewsForTest } from "@/lib/preview/webViewResidency";

// Each block's place, by the order it rendered in: the chat list measures it; here the test
// says (null: not measured yet).
const mockNear: (boolean | null)[] = [];
let mockCovered = false;
let mockRendering = 0;
jest.mock("@/components/rich/useRichBlockPlace", () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- jest.mock factories cannot import
  const React = require("react");
  return {
    useRichBlockPlace: () => {
      const [index] = React.useState(() => mockRendering++);
      const near = mockNear[index];
      return {
        ref: { current: null },
        measured: near !== null,
        near: near === true,
        onScreen: near === true && !mockCovered,
        covered: mockCovered,
      };
    },
  };
});

beforeEach(() => {
  resetInlineWebViewsForTest();
  resetWebViewMountQueueForTest();
  mockNear.length = 0;
  mockCovered = false;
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

  it("lets a block not yet measured take no WebView from the blocks just scrolled past", async () => {
    const blocks = await mountBlocks(3);
    for (let i = 0; i < 3; i += 1) {
      mockNear[i] = false;
      await blocks[i].rerender({});
    }
    // A tall reply mounts below: its charts are not laid out yet.
    const fresh = [];
    for (let i = 0; i < 4; i += 1) {
      mockNear.push(null);
      fresh.push(await renderHook(() => useInlineWebView(true)));
    }
    expect(fresh.map((b) => b.result.current.canMount)).toEqual([false, false, false, false]);
    expect(blocks.map((b) => b.result.current.canMount)).toEqual([true, true, true]);

    // Measured far below: still none of the kept places.
    for (let i = 0; i < 4; i += 1) {
      mockNear[3 + i] = false;
      await fresh[i].rerender({});
    }
    expect(fresh.map((b) => b.result.current.canMount)).toEqual([false, false, false, false]);
    expect(blocks.map((b) => b.result.current.canMount)).toEqual([true, true, true]);
  });

  // Review of #3171: a memory warning while the scanner or Settings covers the chat kept the
  // near blocks' pages, though nobody could see them.
  it("lets a near block go on a memory warning while its chat is covered, and loads it when it shows", async () => {
    const [block] = await mountBlocks(1);
    releaseAwayInlineWebViews();
    expect(block.result.current.canMount).toBe(true); // the chat in front keeps it
    mockCovered = true;
    await block.rerender({});
    expect(block.result.current.canMount).toBe(true); // covered alone lets nothing go
    releaseAwayInlineWebViews();
    await block.rerender({});
    expect(block.result.current.canMount).toBe(false);
    mockCovered = false;
    await block.rerender({});
    expect(block.result.current.canMount).toBe(true);
  });

  it("never mounts a block that is not going to draw in a WebView", async () => {
    mockNear.push(true);
    const block = await renderHook(() => useInlineWebView(false));
    expect(block.result.current.canMount).toBe(false);
  });
});
