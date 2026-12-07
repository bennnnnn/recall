import { useState } from "react";
import { AccessibilityInfo, AppState, ScrollView } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { FeatureShowcase, SLIDES } from "@/features/auth/components/landing/FeatureShowcase";
import { AUTOPLAY_MS } from "@/features/auth/components/landing/useSlideAutoplay";

let mockReduceMotion: boolean | null = false;
jest.mock("@/lib/theme/motion", () => ({
  ...jest.requireActual("@/lib/theme/motion"),
  useReduceMotion: () => mockReduceMotion ?? false,
  useReduceMotionSetting: () => mockReduceMotion,
}));
// As the shared mock, but a key with options shows them, so a label's values can be read.
jest.mock("react-i18next", () => {
  const t = (key: string, options?: object) => (options ? `${key} ${JSON.stringify(options)}` : key);
  return { useTranslation: () => ({ t, i18n: { language: "en" }, ready: true }) };
});
const mockReportFailure = jest.fn();
jest.mock("@/lib/sentry", () => ({
  ...jest.requireActual("@/lib/sentry"),
  reportFailure: (...args: unknown[]) => mockReportFailure(...args),
}));

/** The landing holds the index, as `OnboardingScreen` does. */
function Host({ autoplay = true }: { autoplay?: boolean }) {
  const [index, setIndex] = useState(0);
  return <FeatureShowcase index={index} onIndexChange={setIndex} autoplay={autoplay} />;
}

function selected(screen: Awaited<ReturnType<typeof render>>) {
  return SLIDES.findIndex(
    (slide) => screen.getByLabelText(slide.titleKey).props.accessibilityState?.selected,
  );
}

async function showcase(autoplay = true) {
  const screen = await render(<Host autoplay={autoplay} />);
  await act(async () => {
    fireEvent(screen.getByTestId("landing-showcase"), "layout", {
      nativeEvent: { layout: { width: 360, height: 500 } },
    });
  });
  return screen;
}

beforeEach(() => {
  jest.useFakeTimers();
  mockReduceMotion = false;
});
afterEach(() => jest.useRealTimers());

it("shows every feature, each with its title and words", async () => {
  const screen = await showcase();
  for (const slide of SLIDES) {
    expect(screen.getByTestId(`landing-slide-${slide.key}`)).toBeOnTheScreen();
    expect(screen.getByText(slide.bodyKey)).toBeOnTheScreen();
  }
});

async function wait(ms: number) {
  await act(async () => {
    jest.advanceTimersByTime(ms);
  });
}

it("turns by itself, one slide each wait, and from the last back to the first", async () => {
  const scrollTo = jest.spyOn(ScrollView.prototype, "scrollTo");
  const screen = await showcase();
  await wait(AUTOPLAY_MS - 1);
  expect(selected(screen)).toBe(0);
  for (let slide = 1; slide < SLIDES.length; slide++) {
    await wait(AUTOPLAY_MS);
    expect(selected(screen)).toBe(slide);
    expect(scrollTo).toHaveBeenLastCalledWith({ x: slide * 360, animated: true });
  }
  await wait(AUTOPLAY_MS);
  expect(selected(screen)).toBe(0);
  expect(scrollTo).toHaveBeenLastCalledWith({ x: 0, animated: true });
  scrollTo.mockRestore();
});

it("never turns by itself under Reduce Motion; a swipe still turns it", async () => {
  mockReduceMotion = true;
  const screen = await showcase();
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
  const row = screen.getByTestId("landing-showcase-row");
  await act(async () => {
    fireEvent(row, "scrollBeginDrag");
    fireEvent(row, "momentumScrollEnd", { nativeEvent: { contentOffset: { x: 360 * 1 } } });
  });
  expect(selected(screen)).toBe(1);
});

it("waits while the Reduce Motion setting is not yet known", async () => {
  mockReduceMotion = null;
  const screen = await showcase();
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
});

it("reports a screen-reader query that fails and leaves the slides still", async () => {
  const failure = new Error("no answer");
  jest.mocked(AccessibilityInfo.isScreenReaderEnabled).mockRejectedValueOnce(failure);
  const screen = await showcase();
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
  expect(mockReportFailure).toHaveBeenCalledWith("screen_reader_setting", failure);
});

it("never turns by itself while a screen reader is on", async () => {
  jest.mocked(AccessibilityInfo.isScreenReaderEnabled).mockResolvedValueOnce(true);
  const screen = await showcase();
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
});

it("never turns by itself when the landing is not on screen", async () => {
  const screen = await showcase(false);
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
});

it("stops while the app is in the background and starts again on its return", async () => {
  const listeners: ((state: string) => void)[] = [];
  const appState = jest.spyOn(AppState, "addEventListener").mockImplementation((_type, listener) => {
    listeners.push(listener as (state: string) => void);
    return { remove: jest.fn() } as unknown as ReturnType<typeof AppState.addEventListener>;
  });
  const screen = await showcase();
  await act(async () => listeners.forEach((listener) => listener("background")));
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
  await act(async () => listeners.forEach((listener) => listener("active")));
  await wait(AUTOPLAY_MS);
  expect(selected(screen)).toBe(1);
  appState.mockRestore();
});

it("a finger on the slides holds them; lifting it starts the wait again", async () => {
  const screen = await showcase();
  const row = screen.getByTestId("landing-showcase-row");
  await wait(AUTOPLAY_MS - 1000);
  await act(async () => {
    fireEvent(row, "touchStart");
  });
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
  await act(async () => {
    fireEvent(row, "touchEnd");
  });
  await wait(AUTOPLAY_MS - 1);
  expect(selected(screen)).toBe(0);
  await wait(1);
  expect(selected(screen)).toBe(1);
});

it("a drag holds the slides even after the scroll cancels its touch", async () => {
  const screen = await showcase();
  const row = screen.getByTestId("landing-showcase-row");
  await act(async () => {
    fireEvent(row, "touchStart");
    fireEvent(row, "scrollBeginDrag");
    fireEvent(row, "touchCancel");
  });
  await wait(AUTOPLAY_MS * 5);
  expect(selected(screen)).toBe(0);
});

it("a swipe moves the dot and starts the wait again from its slide", async () => {
  const screen = await showcase();
  const row = screen.getByTestId("landing-showcase-row");
  await wait(AUTOPLAY_MS - 1000);
  await act(async () => {
    fireEvent(row, "scrollBeginDrag");
    fireEvent(row, "scrollEndDrag");
    fireEvent(row, "momentumScrollEnd", { nativeEvent: { contentOffset: { x: 360 * 2 } } });
  });
  expect(selected(screen)).toBe(2);
  await wait(AUTOPLAY_MS - 1);
  expect(selected(screen)).toBe(2);
  await wait(1);
  expect(selected(screen)).toBe(3);
});

it("each slide reads to a screen reader as its page, title and words", async () => {
  const screen = await showcase();
  SLIDES.forEach((slide, index) => {
    const values = { page: index + 1, total: SLIDES.length, title: slide.titleKey, body: slide.bodyKey };
    expect(screen.getByTestId(`landing-slide-${slide.key}`).props.accessibilityLabel).toBe(
      `onboarding.slide_a11y ${JSON.stringify(values)}`,
    );
  });
});

it("a dot takes you to any slide, and the row scrolls there", async () => {
  const scrollTo = jest.spyOn(ScrollView.prototype, "scrollTo");
  const screen = await showcase();
  await act(async () => {
    fireEvent.press(screen.getByLabelText(SLIDES[3].titleKey));
  });
  expect(selected(screen)).toBe(3);
  expect(scrollTo).toHaveBeenLastCalledWith({ x: 3 * 360, animated: true });
  scrollTo.mockRestore();
});

it("a scroll a dot started never turns the slide back", async () => {
  const screen = await showcase();
  await act(async () => {
    fireEvent.press(screen.getByLabelText(SLIDES[2].titleKey));
  });
  // Android ends the programmatic scroll part way; with no finger on it, that is ignored.
  await act(async () => {
    fireEvent(screen.getByTestId("landing-showcase-row"), "momentumScrollEnd", {
      nativeEvent: { contentOffset: { x: 360 * 1 } },
    });
  });
  expect(selected(screen)).toBe(2);
});

it("a swipe sets the slide where it stops", async () => {
  const screen = await showcase();
  const row = screen.getByTestId("landing-showcase-row");
  await act(async () => {
    fireEvent(row, "scrollBeginDrag");
    fireEvent(row, "momentumScrollEnd", { nativeEvent: { contentOffset: { x: 360 * 2 } } });
  });
  expect(selected(screen)).toBe(2);
});

it("a scene takes the room the screen has, within its bounds", () => {
  const { sceneHeight } = jest.requireActual("@/features/auth/components/landing/SceneParts");
  expect(sceneHeight(640)).toBe(250); // a small Android phone still fits
  expect(sceneHeight(727)).toBe(337); // the S23 at display zoom
  expect(sceneHeight(480)).toBe(240); // smaller still: the landing scrolls
  expect(sceneHeight(1280)).toBe(380); // a tablet: no giant card
});

it("a fling still settling when a dot or autoplay turns the slide never turns it back", async () => {
  const screen = await showcase();
  const row = screen.getByTestId("landing-showcase-row");
  await act(async () => {
    fireEvent(row, "scrollBeginDrag");
  });
  await act(async () => {
    fireEvent.press(screen.getByLabelText(SLIDES[2].titleKey));
  });
  await act(async () => {
    fireEvent(row, "momentumScrollEnd", { nativeEvent: { contentOffset: { x: 360 * 0.4 } } });
  });
  expect(selected(screen)).toBe(2);
});

it("words inside a scene keep their size under large system text; the slide's own scale", async () => {
  const screen = await showcase();
  expect(screen.getByText("onboarding.demo_news_ask", { includeHiddenElements: true }).props.maxFontSizeMultiplier).toBe(1);
  expect(screen.getByText(SLIDES[0].bodyKey).props.maxFontSizeMultiplier).toBe(1.3);
});
