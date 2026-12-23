import { act, render } from "@testing-library/react-native";
import { AccessibilityInfo, AppState, Platform } from "react-native";

import { AuthLoadingShell } from "@/components/AuthLoadingShell";
import type { ConnectivityStatus } from "@/lib/network/probe";

// A launch that got no answer used to say "Couldn't sign you in" (a sign-in problem) and wait
// for a tap; an offline phone is told it is offline, and the launch is tried again by itself
// once Raylem answers (auth review, 2026-12-21).

const mockResolve = jest.fn<Promise<ConnectivityStatus>, []>();
let mockLinkChange: (() => void) | null = null;
jest.mock("@/lib/network/probe", () => ({
  resolveConnectivity: () => mockResolve(),
  onLinkChange: (listener: () => void) => {
    mockLinkChange = listener;
    return () => { mockLinkChange = null; };
  },
}));
jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: jest.fn() }));
// The keys, as the shared mock gives them, unless a test sets a key's line here.
const mockLines: Record<string, string> = {};
jest.mock("react-i18next", () => {
  const t = (key: string) => mockLines[key] ?? key;
  return { useTranslation: () => ({ t, i18n: { language: "en" }, ready: true }) };
});
const mockReportFailure = jest.fn();
jest.mock("@/lib/sentry", () => ({
  ...jest.requireActual("@/lib/sentry"),
  reportFailure: (...args: unknown[]) => mockReportFailure(...args),
}));
const mockAppState: ((state: string) => void)[] = [];
// As the real one says it: an "active" after "background" (or a launch there) is a return.
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (heard: (state: string, returned: boolean) => void) => {
    const listener = (state: string) => heard(state, state === "active");
    mockAppState.push(listener);
    return () => { mockAppState.splice(mockAppState.indexOf(listener), 1); };
  },
}));

beforeEach(() => {
  jest.useFakeTimers();
  mockResolve.mockReset();
  mockReportFailure.mockReset();
  mockAppState.length = 0;
});
afterEach(() => {
  jest.useRealTimers();
  jest.restoreAllMocks();
});

it("says the phone is offline, and tries the launch again once Raylem answers", async () => {
  mockResolve.mockResolvedValueOnce("no_internet").mockResolvedValueOnce("no_internet").mockResolvedValue("online");
  const onRetry = jest.fn();
  const ui = await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(ui.getByText("common.offline_try_again")).toBeTruthy();
  await act(async () => { await jest.advanceTimersByTimeAsync(2_000); });
  expect(mockResolve).toHaveBeenCalledTimes(2);
  expect(onRetry).not.toHaveBeenCalled();
  await act(async () => { await jest.advanceTimersByTimeAsync(4_000); });
  expect(onRetry).toHaveBeenCalledTimes(1);
});

// A fixed ten-second loop sent every phone stuck at launch to /health in step, for as long as
// the outage lasted, in the background too (review of #3197).
it("checks less often the longer the connection stays down", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  mockResolve.mockResolvedValue("api_unreachable");
  await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  // 1.5 s doubling to a minute: 7 checks in the first 1.6 minutes, then one a minute.
  expect(mockResolve.mock.calls.length).toBeLessThanOrEqual(16);
  expect(mockResolve.mock.calls.length).toBeGreaterThanOrEqual(12);
});

// A failed launch woken in the background (a push) checked once there: /health and Google's 204
// for a screen no one sees (review of #3197).
it("checks nothing for a launch in the background until the app is opened", async () => {
  const was = AppState.currentState;
  Object.defineProperty(AppState, "currentState", { value: "background", configurable: true, writable: true });
  try {
    mockResolve.mockResolvedValue("no_internet");
    await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
    await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
    expect(mockResolve).not.toHaveBeenCalled();
    await act(async () => { mockAppState.forEach((listener) => listener("active")); });
    expect(mockResolve).toHaveBeenCalledTimes(1);
  } finally {
    Object.defineProperty(AppState, "currentState", { value: was, configurable: true, writable: true });
  }
});

// Woken by a push while offline, opened later on a working network: the launch is tried again.
it("tries a launch from the background again when Raylem answers on return", async () => {
  const was = AppState.currentState;
  Object.defineProperty(AppState, "currentState", { value: "background", configurable: true, writable: true });
  try {
    mockResolve.mockResolvedValue("online");
    const onRetry = jest.fn();
    await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
    await act(async () => { mockAppState.forEach((listener) => listener("active")); });
    expect(onRetry).toHaveBeenCalledTimes(1);
  } finally {
    Object.defineProperty(AppState, "currentState", { value: was, configurable: true, writable: true });
  }
});

it("schedules nothing for a check that answers after the app left", async () => {
  let answer!: (status: ConnectivityStatus) => void;
  mockResolve.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; })).mockResolvedValue("no_internet");
  await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await act(async () => { answer("no_internet"); });
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(mockResolve).toHaveBeenCalledTimes(1);
});

// Offline long enough for the wait to reach a minute, then Wi-Fi back: looked at once, not up to
// 72 s later (review of #3197).
it("checks at once when the phone's link comes back", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  mockResolve.mockResolvedValue("no_internet");
  const onRetry = jest.fn();
  await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { await jest.advanceTimersByTimeAsync(3 * 60_000); });
  const before = mockResolve.mock.calls.length;
  mockResolve.mockResolvedValue("online");
  await act(async () => { mockLinkChange?.(); });
  expect(mockResolve).toHaveBeenCalledTimes(before + 1);
  expect(onRetry).toHaveBeenCalledTimes(1);
});

// A slow check (Wi-Fi with no internet: two timeouts) when a working network joins: its answer is
// the old link's, and the shell looked again only after the whole backoff (review of #3197).
it("looks again at once for a link that changed while it was checking", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  mockResolve.mockResolvedValue("no_internet");
  const onRetry = jest.fn();
  await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { await jest.advanceTimersByTimeAsync(3 * 60_000); });
  let answer: (status: ConnectivityStatus) => void = () => {};
  mockResolve.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  await act(async () => { mockLinkChange?.(); });
  const before = mockResolve.mock.calls.length;
  mockResolve.mockResolvedValue("online");
  await act(async () => { mockLinkChange?.(); });
  expect(mockResolve).toHaveBeenCalledTimes(before);
  await act(async () => { answer("no_internet"); });
  expect(mockResolve).toHaveBeenCalledTimes(before + 1);
  expect(onRetry).toHaveBeenCalledTimes(1);
});

// The first check answers online on a link that changed while it looked (a dead Wi-Fi left for
// mobile data): the launch may have failed on the old link, so it is tried again (review of #3197).
it("tries the launch again when the first check finds the internet on a new link", async () => {
  let answer: (status: ConnectivityStatus) => void = () => {};
  mockResolve.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  const onRetry = jest.fn();
  await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { mockLinkChange?.(); });
  await act(async () => { answer("online"); });
  expect(onRetry).toHaveBeenCalledTimes(1);
});

// The same, with the app sent to the background while the first check ran: the new link was
// not marked, and "online" showed "Couldn't sign you in" with nothing to retry it (review of #3197).
it("tries the launch again when a link changed in the background during the first check", async () => {
  let answer: (status: ConnectivityStatus) => void = () => {};
  mockResolve.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
  const onRetry = jest.fn();
  await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await act(async () => { mockLinkChange?.(); });
  await act(async () => { answer("online"); });
  expect(onRetry).toHaveBeenCalledTimes(1);
  expect(mockResolve).toHaveBeenCalledTimes(1);
});

// A link change while the app is in the background checks nothing there (review of #3197).
it("checks nothing for a link change in the background", async () => {
  mockResolve.mockResolvedValue("no_internet");
  await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => {});
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await act(async () => { mockLinkChange?.(); });
  expect(mockResolve).toHaveBeenCalledTimes(1);
});

// Down for minutes, then away and back: the backoff starts over, so Raylem coming back seconds
// after the return is found in about a second and a half, not a minute (review of #3197).
it("starts the backoff over on a return", async () => {
  jest.spyOn(Math, "random").mockReturnValue(0.5);
  mockResolve.mockResolvedValue("no_internet");
  const onRetry = jest.fn();
  await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { await jest.advanceTimersByTimeAsync(5 * 60_000); });
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await act(async () => { mockAppState.forEach((listener) => listener("active")); });
  const before = mockResolve.mock.calls.length;
  mockResolve.mockResolvedValue("online");
  await act(async () => { await jest.advanceTimersByTimeAsync(2_000); });
  expect(mockResolve).toHaveBeenCalledTimes(before + 1);
  expect(onRetry).toHaveBeenCalledTimes(1);
});

it("checks nothing in the background, and at once on return", async () => {
  mockResolve.mockResolvedValue("no_internet");
  await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(mockResolve).toHaveBeenCalledTimes(1);
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(mockResolve).toHaveBeenCalledTimes(1);
  await act(async () => { mockAppState.forEach((listener) => listener("active")); });
  expect(mockResolve).toHaveBeenCalledTimes(2);
});

it("names no reason while the connection is still being checked", async () => {
  mockResolve.mockReturnValue(new Promise(() => {}));
  const ui = await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(ui.queryByText("login.error_generic")).toBeNull();
  expect(ui.queryByRole("alert")).toBeNull();
  expect(ui.getByText("common.retry")).toBeTruthy();
});

// The reason appears seconds after the spinner, beside Retry: VoiceOver said nothing of it, as
// only Android reads a live region (review of #3197).
it("announces the reason when it replaces the spinner", async () => {
  const announce = jest.spyOn(AccessibilityInfo, "announceForAccessibility").mockImplementation(() => {});
  const os = Platform.OS;
  Platform.OS = "ios";
  try {
    mockResolve.mockResolvedValue("no_internet");
    await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
    await act(async () => {});
    expect(announce).toHaveBeenCalledWith("common.offline_try_again");
  } finally {
    Platform.OS = os;
  }
});

// The reason's room was two lines fixed: a third (a large text size, Spanish on a narrow phone)
// moved Retry and Sign out as it replaced the spinner (review of #3197). The room is the longest
// reason's, laid out unseen and unheard from the start.
it("holds the longest reason's room, unseen, while the connection is checked", async () => {
  // The sign-in's line, the last of the three, is the longest in this language.
  const longest = "We couldn't sign you in. Check your connection and try once more.";
  mockLines["login.error_generic"] = longest;
  try {
    mockResolve.mockReturnValue(new Promise(() => {}));
    const ui = await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
    await act(async () => {});
    expect(ui.queryByText(longest)).toBeNull();
    expect(ui.getByText(longest, { includeHiddenElements: true })).toBeTruthy();
  } finally {
    delete mockLines["login.error_generic"];
  }
});

it("says Raylem is not responding when the internet is up but Raylem is not", async () => {
  mockResolve.mockResolvedValue("api_unreachable");
  const ui = await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(ui.getByText("common.api_unreachable")).toBeTruthy();
});

it("keeps the sign-in line, and retries nothing by itself, for a failure while online", async () => {
  mockResolve.mockResolvedValue("online");
  const onRetry = jest.fn();
  const ui = await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { await jest.advanceTimersByTimeAsync(30_000); });
  expect(ui.getByText("login.error_generic")).toBeTruthy();
  expect(onRetry).not.toHaveBeenCalled();
  expect(mockResolve).toHaveBeenCalledTimes(1);
});

// The check itself failing (the probe module, a bug in it) is taken as online, and reported under
// the startup check's own area (review of #3197).
it("takes a check that throws as online: the first keeps the sign-in line, and is reported", async () => {
  const thrown = new Error("probe broke");
  mockResolve.mockRejectedValue(thrown);
  const onRetry = jest.fn();
  const ui = await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(ui.getByText("login.error_generic")).toBeTruthy();
  expect(mockReportFailure).toHaveBeenCalledWith("startup_connection", thrown);
  expect(onRetry).not.toHaveBeenCalled();
});

it("takes a later check that throws as online, and tries the launch again once", async () => {
  mockResolve.mockResolvedValueOnce("no_internet").mockRejectedValue(new Error("probe broke"));
  const onRetry = jest.fn();
  await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => { await jest.advanceTimersByTimeAsync(10 * 60_000); });
  expect(onRetry).toHaveBeenCalledTimes(1);
  expect(mockReportFailure).toHaveBeenCalledWith("startup_connection", expect.any(Error));
});
