/** Where a rich block is on the screen, and how often the list asks. */
import { createRichViewportFeed, richBlockPlace, RICH_VIEWPORT_TICK_MS } from "@/lib/richViewport";

const WINDOW = 800;

describe("richBlockPlace", () => {
  it.each([
    ["on screen", 100, 200, { near: true, onScreen: true }],
    ["just above the screen", -250, 200, { near: true, onScreen: false }],
    ["just below the screen", 900, 200, { near: true, onScreen: false }],
    ["a screen above", -1000, 200, { near: false, onScreen: false }],
    ["a screen below", 1300, 200, { near: false, onScreen: false }],
    ["taller than the screen, across it", -500, 2000, { near: true, onScreen: true }],
  ])("%s, before the list has measured itself", (_label, top, height, place) => {
    expect(richBlockPlace(top, height, WINDOW, null)).toEqual(place);
  });

  // The list shows 100–600: a header above it, the composer (or the keyboard) below.
  const SEEN = { top: 100, bottom: 600 };

  it.each([
    ["in the band the list shows", 300, 100, { near: true, onScreen: true }],
    ["behind the composer or the keyboard", 620, 150, { near: true, onScreen: false }],
    ["under the header", -20, 100, { near: true, onScreen: false }],
    ["a screen below the band", 1100, 100, { near: false, onScreen: false }],
  ])("%s", (_label, top, height, place) => {
    expect(richBlockPlace(top, height, WINDOW, SEEN)).toEqual(place);
  });
});

describe("createRichViewportFeed", () => {
  beforeEach(() => jest.useFakeTimers());
  afterEach(() => jest.useRealTimers());

  it("measures at once, then at most once a tick, and once more after the scroll stops", () => {
    const feed = createRichViewportFeed();
    const listener = jest.fn();
    feed.subscribe(listener);

    feed.moved();
    expect(listener).toHaveBeenCalledTimes(1);
    for (let i = 0; i < 5; i += 1) feed.moved();
    expect(listener).toHaveBeenCalledTimes(1);

    jest.advanceTimersByTime(RICH_VIEWPORT_TICK_MS);
    expect(listener).toHaveBeenCalledTimes(2);
    jest.advanceTimersByTime(RICH_VIEWPORT_TICK_MS * 3);
    expect(listener).toHaveBeenCalledTimes(2);

    feed.moved();
    expect(listener).toHaveBeenCalledTimes(3);
  });

  it("lets the list measure its own band before its blocks measure theirs", () => {
    const order: string[] = [];
    const feed = createRichViewportFeed();
    feed.measureFirst(() => order.push("list"));
    feed.subscribe(() => order.push("block"));
    feed.moved();
    expect(order).toEqual(["list", "block"]);
  });

  it("stops its timer when the list goes", () => {
    const feed = createRichViewportFeed();
    const listener = jest.fn();
    feed.subscribe(listener);
    feed.moved();
    feed.moved();
    feed.stop();
    jest.advanceTimersByTime(RICH_VIEWPORT_TICK_MS * 2);
    expect(listener).toHaveBeenCalledTimes(1);
  });
});
