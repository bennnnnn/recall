/**
 * @jest-environment ./jest.timeZoneEnvironment.js
 */
import { act, render } from "@testing-library/react-native";
import { Dimensions, View } from "react-native";

import { CircularClockBlock } from "@/components/rich/CircularClockBlock";
import { createListenerSet } from "@/lib/listenerSet";
import { RichViewportContext } from "@/lib/richViewport";
import { refreshPhoneClock } from "@/lib/datetime/format";

declare const setTestTimeZone: (zone: string) => void;

// A cold start: the cached account has no zone until /auth/me answers.
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({ user: { timezone: "", locale: "en" } }),
}));
jest.mock("@/lib/datetime/phoneClock", () => {
  const actual = jest.requireActual<typeof import("@/lib/datetime/phoneClock")>("@/lib/datetime/phoneClock");
  return { ...actual, readPhoneClock: () => ({ timeZone: actual.deviceTimeZone(), hourCycle: "h12" }) };
});

// Where the clock is: the chat list measures it; here the test says.
const mockPlace = { close: true, real: false };
jest.mock("@/components/rich/useRichBlockPlace", () => ({
  useRichBlockPlace: () => mockPlace.real
    ? jest.requireActual("@/components/rich/useRichBlockPlace").useRichBlockPlace()
    : { ref: { current: null }, close: mockPlace.close },
}));

const NOW = new Date("2026-10-25T23:30:09Z");
const spaced = (text: string) => new RegExp(`^${text.replace(/ /g, "\\s")}$`);

beforeEach(() => {
  mockPlace.close = true;
  mockPlace.real = false;
  jest.useFakeTimers({ now: NOW });
  setTestTimeZone("America/New_York");
  refreshPhoneClock();
});
afterEach(() => jest.useRealTimers());

it("shows the user's own time when the fence names no zone, not UTC", async () => {
  const view = await render(<CircularClockBlock content="" />);
  expect(view.getByText(spaced("7:30:09 PM"))).toBeTruthy();
  expect(view.getByText("Sunday, October 25, 2026")).toBeTruthy();
  expect(view.getByText("EDT")).toBeTruthy();
});

it("shows the city the fence names, in the app's way of writing dates", async () => {
  const view = await render(<CircularClockBlock content="Asia/Kathmandu" />);
  expect(view.getByText(spaced("5:15:09 AM"))).toBeTruthy();
  expect(view.getByText("Monday, October 26, 2026")).toBeTruthy();
  expect(view.getByText(/^(GMT\+5:45|NPT)$/)).toBeTruthy();
});

it("draws the user's time for a zone no engine knows instead of throwing", async () => {
  const view = await render(<CircularClockBlock content="Mars/Olympus_Mons" />);
  expect(view.getByText(spaced("7:30:09 PM"))).toBeTruthy();
});

it("stands still while away, and shows the right time as it comes back", async () => {
  const view = await render(<CircularClockBlock content="" />);
  await act(async () => { jest.advanceTimersByTime(1000); });
  expect(view.getByText(spaced("7:30:10 PM"))).toBeTruthy();

  mockPlace.close = false;
  await view.rerender(<CircularClockBlock content="" />);
  await act(async () => { jest.advanceTimersByTime(60_000); });
  expect(view.getByText(spaced("7:30:10 PM"))).toBeTruthy();

  mockPlace.close = true;
  await view.rerender(<CircularClockBlock content="" />);
  expect(view.getByText(spaced("7:31:10 PM"))).toBeTruthy();
});

it("is measured in its chat: it stops scrolled far away, and goes on nearing the screen", async () => {
  mockPlace.real = true;
  const place = { top: 100 };
  const measure = jest.spyOn(View.prototype as unknown as { measureInWindow: (done: (...at: number[]) => void) => void }, "measureInWindow")
    .mockImplementation((done) => done(0, place.top, 300, 200));
  const moves = createListenerSet();
  const viewport = { subscribe: moves.subscribe, seen: () => null, active: true, shown: true };
  const view = await render(
    <RichViewportContext.Provider value={viewport}><CircularClockBlock content="" /></RichViewportContext.Provider>,
  );
  const goTo = (top: number) => act(async () => { place.top = top; moves.emit(); });
  await goTo(100);
  await act(async () => { jest.advanceTimersByTime(1000); });
  const moving = view.getByText(/^7:30:1\d\sPM$/).props.children;
  await goTo(9000);
  await act(async () => { jest.advanceTimersByTime(60_000); });
  expect(view.getByText(moving)).toBeTruthy();
  // Just under the window's end: not seen yet, and already on the time it will show.
  await goTo(Dimensions.get("window").height + 50);
  expect(view.getByText(/^7:31:1\d\sPM$/)).toBeTruthy();
  measure.mockRestore();
});
