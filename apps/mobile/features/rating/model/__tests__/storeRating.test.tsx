import { AppState, Keyboard } from "react-native";

import { ratingUseForTest as ratingUse, resetRatingForTest } from "@/features/rating/model/storeRating";
import { emitAppEvent } from "@/lib/appEvents";

const mockStore = { isAvailableAsync: jest.fn(), requestReview: jest.fn() };
let mockNative = true;
jest.mock("expo-modules-core", () => ({ requireOptionalNativeModule: () => (mockNative ? {} : null) }));
jest.mock("expo-store-review", () => mockStore);
jest.mock("expo-file-system/legacy", () => ({
  documentDirectory: "file:///docs/",
  getInfoAsync: jest.fn(async () => ({ exists: false })),
  readAsStringAsync: jest.fn(),
  writeAsStringAsync: jest.fn(async () => undefined),
  deleteAsync: jest.fn(async () => undefined),
}));

jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const noteReply = async (whole: boolean) => { emitAppEvent("replyEnded", { whole }); await jest.advanceTimersByTimeAsync(0); };
const noteThumb = (up: boolean) => emitAppEvent("replyRated", { up });
const offerRating = () => emitAppEvent("newChatTapped", {});
const PAUSE_MS = 1_200;
const ASK_AGAIN_AFTER_MS = 122 * 24 * 60 * 60 * 1000;
const DAY = 24 * 60 * 60 * 1000;
const START = new Date(2026, 11, 1, 12).getTime();
const pause = () => jest.advanceTimersByTimeAsync(PAUSE_MS);
/** `perDay` finished replies on each of `days` days; the clock ends on the last. */
async function use(days: number, perDay: number) {
  for (let day = 0; day < days; day += 1) {
    if (day > 0) jest.setSystemTime(Date.now() + DAY);
    for (let reply = 0; reply < perDay; reply += 1) await noteReply(true);
  }
}

let keyboardUp: jest.SpyInstance;
beforeEach(async () => {
  jest.useFakeTimers({ now: START });
  mockNative = true;
  mockStore.isAvailableAsync.mockReset().mockResolvedValue(true);
  mockStore.requestReview.mockReset().mockResolvedValue(undefined);
  keyboardUp = jest.spyOn(Keyboard, "isVisible").mockReturnValue(false);
  AppState.currentState = "active";
  resetRatingForTest();
  await ratingUse.set({ days: 0, lastDay: "", replies: 0, askedAt: 0 });
});
afterEach(() => { jest.useRealTimers(); keyboardUp.mockRestore(); });

it.each([
  ["a first day, however busy", 1, 30, 0],
  ["three days, few replies", 3, 1, 0],
  ["three days and ten replies", 3, 4, 1],
])("%s", async (_, days, perDay, asks) => {
  await use(days, perDay);
  offerRating();
  await pause();
  expect(mockStore.requestReview).toHaveBeenCalledTimes(asks);
});

it("asks after a thumbs-up, and not again for a third of a year", async () => {
  await use(3, 4);
  noteThumb(true);
  await pause();
  expect(mockStore.requestReview).toHaveBeenCalledTimes(1);
  jest.setSystemTime(Date.now() + ASK_AGAIN_AFTER_MS - DAY);
  noteThumb(true);
  await pause();
  expect(mockStore.requestReview).toHaveBeenCalledTimes(1);
  jest.setSystemTime(Date.now() + 2 * DAY);
  noteThumb(true);
  await pause();
  expect(mockStore.requestReview).toHaveBeenCalledTimes(2);
});

it.each<[string, () => void | Promise<void>]>([
  ["a reply that failed", () => noteReply(false)],
  ["a thumbs-down", () => noteThumb(false)],
  ["a message that got no reply", () => emitAppEvent("replyAsked", {})],
])("does not ask after %s", async (_, bad) => {
  await use(3, 4);
  await bad();
  offerRating();
  await pause();
  expect(mockStore.requestReview).not.toHaveBeenCalled();
});

it.each<[string, () => void]>([
  ["the keyboard is up", () => keyboardUp.mockReturnValue(true)],
  ["the app was left", () => { AppState.currentState = "background"; }],
  ["the store cannot show it (TestFlight)", () => mockStore.isAvailableAsync.mockResolvedValue(false)],
  ["the build has no such module", () => { mockNative = false; }],
])("keeps its ask while %s", async (_, block) => {
  await use(3, 4);
  block();
  offerRating();
  await pause();
  expect(mockStore.requestReview).not.toHaveBeenCalled();
  expect(ratingUse.peek()?.askedAt).toBe(0);
});

it("does not ask over a reply still coming, whatever older one is liked", async () => {
  await use(3, 4);
  emitAppEvent("replyAsked", {});
  noteThumb(true);
  await pause();
  expect(mockStore.requestReview).not.toHaveBeenCalled();
  await noteReply(true);
  noteThumb(true);
  await pause();
  expect(mockStore.requestReview).toHaveBeenCalledTimes(1);
});

it("asks again when the store failed to take the ask", async () => {
  await use(3, 4);
  mockStore.requestReview.mockRejectedValueOnce(new Error("ERR_STORE_REVIEW_FAILED"));
  offerRating();
  await pause();
  expect(ratingUse.peek()?.askedAt).toBe(0);
  offerRating();
  await pause();
  expect(mockStore.requestReview).toHaveBeenCalledTimes(2);
});

it("counts two replies that end together as two", async () => {
  await Promise.all([noteReply(true), noteReply(true)]);
  expect(ratingUse.peek()).toMatchObject({ days: 1, replies: 2 });
});
