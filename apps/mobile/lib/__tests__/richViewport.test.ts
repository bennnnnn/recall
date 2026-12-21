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
  ])("%s", (_label, top, height, place) => {
    expect(richBlockPlace(top, height, WINDOW)).toEqual(place);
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
