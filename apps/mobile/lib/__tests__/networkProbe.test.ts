import {
  checkPublicReachability,
  classifyConnectivity,
  onLinkChange,
  resolveConnectivity,
} from "@/lib/network/probe";

const mockRefresh = jest.fn();
const mockConfigure = jest.fn();
const mockCheckHealth = jest.fn();
type LinkListener = (state: { isConnected: boolean | null; type: string; details?: { ipAddress?: string } | null }) => void;
let mockNetInfo: LinkListener | null = null;

jest.mock("@react-native-community/netinfo", () => ({
  __esModule: true,
  default: {
    refresh: (...args: unknown[]) => mockRefresh(...args),
    configure: (...args: unknown[]) => mockConfigure(...args),
    addEventListener: (listener: LinkListener) => {
      mockNetInfo = listener;
      return () => { mockNetInfo = null; };
    },
  },
}));

jest.mock("@/lib/api/connectivity", () => ({
  checkHealth: (...args: unknown[]) => mockCheckHealth(...args),
}));

const mockFetch = jest.fn();
globalThis.fetch = mockFetch as unknown as typeof fetch;

beforeEach(() => {
  mockRefresh.mockReset();
  mockCheckHealth.mockReset();
  mockFetch.mockReset();
});

// A failed launch shows only its shell, before NetworkProvider configures NetInfo: unconfigured,
// NetInfo polls Google every 5 s beside the probe (review of #3197).
it("turns NetInfo's own reachability check off before its first check", async () => {
  mockRefresh.mockResolvedValue(null);
  mockCheckHealth.mockResolvedValue(true);
  await resolveConnectivity();
  expect(mockConfigure).toHaveBeenCalledWith({ reachabilityShouldRun: expect.any(Function) });
  const { reachabilityShouldRun } = mockConfigure.mock.calls[0][0] as { reachabilityShouldRun: () => boolean };
  expect(reachabilityShouldRun()).toBe(false);
});

// The startup check looks again at once on a new link (review of #3197): not for the state
// NetInfo reports on subscribing, and not for a report that changes nothing.
it("tells of a change of link, not of the first report or a repeat", () => {
  const changed = jest.fn();
  const stop = onLinkChange(changed);
  mockNetInfo?.({ isConnected: false, type: "none" });
  mockNetInfo?.({ isConnected: false, type: "none" });
  expect(changed).not.toHaveBeenCalled();
  mockNetInfo?.({ isConnected: true, type: "wifi" });
  expect(changed).toHaveBeenCalledTimes(1);
  mockNetInfo?.({ isConnected: true, type: "cellular" });
  expect(changed).toHaveBeenCalledTimes(2);
  // Another Wi-Fi network is a new link, though it is Wi-Fi again (review of #3197).
  mockNetInfo?.({ isConnected: true, type: "wifi", details: { ipAddress: "10.0.0.5" } });
  mockNetInfo?.({ isConnected: true, type: "wifi", details: { ipAddress: "192.168.1.20" } });
  expect(changed).toHaveBeenCalledTimes(4);
  mockNetInfo?.({ isConnected: true, type: "wifi", details: { ipAddress: "192.168.1.20" } });
  expect(changed).toHaveBeenCalledTimes(4);
  stop();
  expect(mockNetInfo).toBeNull();
});

describe("classifyConnectivity", () => {
  it("is online when the API is reachable", () => {
    expect(classifyConnectivity(true, false)).toBe("online");
    expect(classifyConnectivity(true, true)).toBe("online");
  });

  it("is api_unreachable when the internet works but the API does not", () => {
    expect(classifyConnectivity(false, true)).toBe("api_unreachable");
  });

  it("is no_internet when both probes fail", () => {
    expect(classifyConnectivity(false, false)).toBe("no_internet");
  });
});

describe("checkPublicReachability", () => {
  it("returns true on generate_204", async () => {
    mockFetch.mockResolvedValueOnce({ ok: true, status: 204 });
    await expect(checkPublicReachability()).resolves.toBe(true);
  });

  it("returns false when fetch fails", async () => {
    mockFetch.mockRejectedValueOnce(new Error("offline"));
    await expect(checkPublicReachability()).resolves.toBe(false);
  });
});

describe("resolveConnectivity", () => {
  it("probes even when NetInfo reports connected", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: true, isInternetReachable: false });
    mockCheckHealth.mockResolvedValueOnce(true);
    mockFetch.mockResolvedValueOnce({ ok: true, status: 204 });
    await expect(resolveConnectivity()).resolves.toBe("online");
    expect(mockCheckHealth).toHaveBeenCalled();
  });

  it("does not ask Google when our API answers", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: true, isInternetReachable: true });
    mockCheckHealth.mockResolvedValueOnce(true);
    await expect(resolveConnectivity()).resolves.toBe("online");
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("is api_unreachable when the link is up, public internet works, and health fails", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: true, isInternetReachable: true });
    mockCheckHealth.mockResolvedValueOnce(false);
    mockFetch.mockResolvedValueOnce({ ok: true, status: 204 });
    await expect(resolveConnectivity()).resolves.toBe("api_unreachable");
  });

  it("is no_internet when the link is up but both probes fail", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: true, isInternetReachable: true });
    mockCheckHealth.mockResolvedValueOnce(false);
    mockFetch.mockRejectedValueOnce(new Error("offline"));
    await expect(resolveConnectivity()).resolves.toBe("no_internet");
  });

  it("is online when NetInfo is stale offline but API health succeeds", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: false, isInternetReachable: false });
    mockCheckHealth.mockResolvedValueOnce(true);
    mockFetch.mockRejectedValueOnce(new Error("blocked"));
    await expect(resolveConnectivity()).resolves.toBe("online");
  });

  it("is api_unreachable when API fails but public internet works", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: false, isInternetReachable: false });
    mockCheckHealth.mockResolvedValueOnce(false);
    mockFetch.mockResolvedValueOnce({ ok: true, status: 204 });
    await expect(resolveConnectivity()).resolves.toBe("api_unreachable");
  });

  it("recovers when NetInfo refresh hangs after reconnect", async () => {
    jest.useFakeTimers();
    try {
      mockRefresh.mockReturnValueOnce(new Promise(() => undefined));
      mockCheckHealth.mockResolvedValueOnce(true);
      mockFetch.mockResolvedValueOnce({ ok: true, status: 204 });
      const result = resolveConnectivity();

      await jest.advanceTimersByTimeAsync(1_000);

      await expect(result).resolves.toBe("online");
    } finally {
      jest.useRealTimers();
    }
  });

  it("classifies hung API + successful public probe as api_unreachable", async () => {
    jest.useFakeTimers();
    try {
      mockRefresh.mockResolvedValueOnce({ isConnected: false, isInternetReachable: false });
      mockCheckHealth.mockReturnValueOnce(new Promise(() => undefined));
      mockFetch.mockResolvedValueOnce({ ok: true, status: 204 });
      const result = resolveConnectivity();

      await jest.advanceTimersByTimeAsync(3_500);

      await expect(result).resolves.toBe("api_unreachable");
    } finally {
      jest.useRealTimers();
    }
  });

  it("settles no_internet when every reconnect probe hangs", async () => {
    jest.useFakeTimers();
    try {
      mockRefresh.mockReturnValueOnce(new Promise(() => undefined));
      mockCheckHealth.mockReturnValueOnce(new Promise(() => undefined));
      mockFetch.mockReturnValueOnce(new Promise(() => undefined));
      const result = resolveConnectivity();

      await jest.advanceTimersByTimeAsync(1_000);
      await jest.advanceTimersByTimeAsync(3_500);
      await jest.advanceTimersByTimeAsync(3_500);

      await expect(result).resolves.toBe("no_internet");
    } finally {
      jest.useRealTimers();
    }
  });

  it("is no_internet when NetInfo, API, and public probe all fail", async () => {
    mockRefresh.mockResolvedValueOnce({ isConnected: false, isInternetReachable: false });
    mockCheckHealth.mockResolvedValueOnce(false);
    mockFetch.mockRejectedValueOnce(new Error("offline"));
    await expect(resolveConnectivity()).resolves.toBe("no_internet");
  });
});
