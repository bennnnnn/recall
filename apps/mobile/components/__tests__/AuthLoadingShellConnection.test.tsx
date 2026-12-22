import { act, render } from "@testing-library/react-native";

import { AuthLoadingShell } from "@/components/AuthLoadingShell";
import type { ConnectivityStatus } from "@/lib/network/probe";

// A launch that got no answer used to say "Couldn't sign you in" (a sign-in problem) and wait
// for a tap; an offline phone is told it is offline, and the launch is tried again by itself
// once Raylem answers (auth review, 2026-12-21).

const mockResolve = jest.fn<Promise<ConnectivityStatus>, []>();
jest.mock("@/lib/network/probe", () => ({ resolveConnectivity: () => mockResolve() }));
jest.mock("@/ui/overlay/dialogs", () => ({ confirmDialog: jest.fn() }));

beforeEach(() => {
  jest.useFakeTimers();
  mockResolve.mockReset();
});
afterEach(() => jest.useRealTimers());

it("says the phone is offline, and tries the launch again once Raylem answers", async () => {
  mockResolve.mockResolvedValueOnce("no_internet").mockResolvedValueOnce("no_internet").mockResolvedValue("online");
  const onRetry = jest.fn();
  const ui = await render(<AuthLoadingShell failed onRetry={onRetry} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(ui.getByText("common.offline_try_again")).toBeTruthy();
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(onRetry).not.toHaveBeenCalled();
  await act(async () => { await jest.advanceTimersByTimeAsync(10_000); });
  expect(onRetry).toHaveBeenCalledTimes(1);
});

it("names no reason while the connection is still being checked", async () => {
  mockResolve.mockReturnValue(new Promise(() => {}));
  const ui = await render(<AuthLoadingShell failed onRetry={jest.fn()} onSignOut={async () => {}} />);
  await act(async () => {});
  expect(ui.queryByText("login.error_generic")).toBeNull();
  expect(ui.queryByRole("alert")).toBeNull();
  expect(ui.getByText("common.retry")).toBeTruthy();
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
