/**
 * Which inline WebView blocks keep their WebView: every block near the screen, and of
 * the blocks that left it the most recently near, up to the cap.
 */
import {
  forgetInlineWebView,
  isInlineWebViewResident,
  MAX_RESIDENT_INLINE_WEBVIEWS,
  releaseAwayInlineWebViews,
  resetInlineWebViewsForTest,
  setInlineWebViewNear,
  subscribeInlineWebViews,
} from "@/lib/preview/webViewResidency";

const resident = (...ids: string[]) => ids.filter(isInlineWebViewResident);

beforeEach(() => resetInlineWebViewsForTest());

describe("webViewResidency", () => {
  it("caps resident WebViews at three", () => {
    expect(MAX_RESIDENT_INLINE_WEBVIEWS).toBe(3);
  });

  it("keeps the most recently near blocks once they leave the screen, and lets the oldest go", () => {
    for (const id of ["a", "b", "c", "d"]) setInlineWebViewNear(id, true);
    expect(resident("a", "b", "c", "d")).toEqual(["a", "b", "c", "d"]);

    // Scrolled down past a, then b, then c: three remain while d is near.
    for (const id of ["a", "b", "c"]) setInlineWebViewNear(id, false);
    expect(resident("a", "b", "c", "d")).toEqual(["b", "c", "d"]);

    setInlineWebViewNear("e", true);
    expect(resident("a", "b", "c", "d", "e")).toEqual(["c", "d", "e"]);
  });

  it("lets every block away from the screen go on a memory warning, and loads one again when it comes back", () => {
    for (const id of ["a", "b", "c"]) setInlineWebViewNear(id, true);
    for (const id of ["a", "b"]) setInlineWebViewNear(id, false);
    expect(resident("a", "b", "c")).toEqual(["a", "b", "c"]);
    const heard = jest.fn();
    subscribeInlineWebViews(heard);
    releaseAwayInlineWebViews();
    expect(resident("a", "b", "c")).toEqual(["c"]);
    expect(heard).toHaveBeenCalledTimes(1);
    // A later move keeps them gone until they come near again.
    setInlineWebViewNear("d", false);
    expect(resident("a", "b", "c", "d")).toEqual(["c"]);
    setInlineWebViewNear("a", true);
    expect(resident("a", "b", "c")).toEqual(["a", "c"]);
    // Nothing away to let go: no one is told.
    releaseAwayInlineWebViews();
    expect(heard).toHaveBeenCalledTimes(2);
  });

  it("lets near blocks go on a memory warning only while their chat is covered", () => {
    setInlineWebViewNear("a", true);
    setInlineWebViewNear("b", true, true);
    releaseAwayInlineWebViews();
    expect(resident("a", "b")).toEqual(["a"]);
    // Another block's move does not hand it back while the chat stays covered.
    setInlineWebViewNear("c", false);
    expect(resident("a", "b", "c")).toEqual(["a"]);
    // The chat shows again: it loads again.
    setInlineWebViewNear("b", true, false);
    expect(resident("a", "b")).toEqual(["a", "b"]);
  });

  it("counts a near block let go while covered as holding no WebView", () => {
    setInlineWebViewNear("covered", true, true);
    releaseAwayInlineWebViews();
    // Another screen's blocks come and go: all three slots are theirs to keep.
    for (const id of ["p", "q", "r"]) setInlineWebViewNear(id, true);
    for (const id of ["p", "q", "r"]) setInlineWebViewNear(id, false);
    expect(resident("covered", "p", "q", "r")).toEqual(["p", "q", "r"]);
  });

  it("never takes a WebView from a block near the screen, however many there are", () => {
    for (const id of ["a", "b", "c", "d", "e"]) setInlineWebViewNear(id, true);
    expect(resident("a", "b", "c", "d", "e")).toHaveLength(5);
  });

  it("gives a block back its WebView when it comes near again", () => {
    for (const id of ["a", "b", "c", "d"]) setInlineWebViewNear(id, true);
    for (const id of ["a", "b", "c", "d"]) setInlineWebViewNear(id, false);
    expect(isInlineWebViewResident("a")).toBe(false);

    setInlineWebViewNear("a", true);
    expect(isInlineWebViewResident("a")).toBe(true);
    // The block that left the screen longest ago makes room.
    expect(resident("b", "c", "d")).toEqual(["c", "d"]);
  });

  it("hands an unmounted block's place to the next block to leave the screen, never to one off it", () => {
    for (const id of ["a", "b", "c", "d"]) setInlineWebViewNear(id, true);
    for (const id of ["a", "b", "c", "d"]) setInlineWebViewNear(id, false);
    expect(resident("a", "b", "c", "d")).toEqual(["b", "c", "d"]);

    forgetInlineWebView("d");
    // Off screen, a has nothing to show: it does not load again.
    expect(isInlineWebViewResident("a")).toBe(false);
    for (const id of ["e", "f"]) setInlineWebViewNear(id, true);
    setInlineWebViewNear("e", false);
    setInlineWebViewNear("f", false);
    expect(resident("a", "b", "c", "e", "f")).toEqual(["c", "e", "f"]);
  });

  it("tells its listeners only when a block gains or loses its WebView", () => {
    const listener = jest.fn();
    subscribeInlineWebViews(listener);
    setInlineWebViewNear("a", true);
    expect(listener).toHaveBeenCalledTimes(1);
    setInlineWebViewNear("a", true);
    setInlineWebViewNear("a", false); // still kept: under the cap
    expect(listener).toHaveBeenCalledTimes(1);
  });
});
