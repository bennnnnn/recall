import React from "react";
import { AppState } from "react-native";
import NetInfo from "@react-native-community/netinfo";
import { act, render } from "@testing-library/react-native";

import { retryDelayMs, useNetworkStatus } from "@/lib/network/useNetworkStatus";
import { reportConnectionAnswered, reportConnectionFailure } from "@/lib/api/connectionFailures";
import { resolveConnectivity } from "@/lib/network/probe";
import { prioritizeRecovery, recoveryPaused, waitForRecovery } from "@/lib/network/recovery";
import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";
import { backSinceLost } from "@/lib/network/outage";

jest.mock("@react-native-community/netinfo", () => ({
  __esModule: true,
  default: {
    fetch: jest.fn(async () => ({ isConnected: false, isInternetReachable: false })),
    addEventListener: jest.fn(() => () => {}),
  },
}));
jest.mock("@/lib/network/probe", () => ({
  configureNetInfo: jest.fn(),
  resolveConnectivity: jest.fn(),
}));
jest.mock("@/lib/network/reconnectRefresh", () => {
  let lostAt = 0;
  return {
    reportReconnected: jest.fn(),
    reportDisconnected: jest.fn(() => { lostAt = Date.now(); }),
    connectionLostAt: () => lostAt,
  };
});

const probe = resolveConnectivity as jest.MockedFunction<typeof resolveConnectivity>;
let status: ReturnType<typeof useNetworkStatus>["status"];
let values: ReturnType<typeof useNetworkStatus>[] = [];
function Probe() {
  const value = useNetworkStatus();
  React.useLayoutEffect(() => {
    status = value.status;
    values.push(value);
  });
  return null;
}

async function flush() {
  for (let i = 0; i < 10; i += 1) await Promise.resolve();
}

/** Let each probe settle before the next tick, as real time would. */
async function elapse(ms: number) {
  await act(async () => {
    for (let at = 0; at < ms; at += 500) {
      jest.advanceTimersByTime(500);
      await flush();
    }
  });
}

describe("useNetworkStatus offline polling", () => {
  const addListener = AppState.addEventListener as unknown as jest.Mock;
  const defaultAddListener = addListener.getMockImplementation();
  const handlers = new Set<(state: string) => void>();
  const setAppState = async (state: string) => {
    await act(async () => {
      for (const handler of [...handlers]) handler(state);
      await flush();
    });
  };

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    jest.spyOn(Math, "random").mockReturnValue(0.5); // no jitter: delays are exact
    handlers.clear();
    (NetInfo.fetch as jest.Mock).mockResolvedValue({ isConnected: false, isInternetReachable: false });
    probe.mockResolvedValue("no_internet");
    addListener.mockImplementation((event: string, handler: (state: string) => void) => {
      if (event !== "change") return { remove: jest.fn() };
      handlers.add(handler);
      return { remove: () => handlers.delete(handler) };
    });
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
    jest.restoreAllMocks();
    addListener.mockImplementation(defaultAddListener);
  });

  it("stops probing while the app is in the background and resumes on return", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("no_internet");
    const opened = probe.mock.calls.length;
    await elapse(6_000);
    expect(probe.mock.calls.length).toBe(opened + 2); // at 1.5 s and 4.5 s

    // Nobody sees the banner in the background, so the loop must not run there.
    await setAppState("background");
    const atBackground = probe.mock.calls.length;
    await elapse(60_000);
    expect(probe.mock.calls.length).toBe(atBackground);

    probe.mockResolvedValue("online");
    await setAppState("active");
    expect(probe.mock.calls.length).toBeGreaterThan(atBackground);
    expect(status).toBe("online");
  });
});

describe("useNetworkStatus degraded backoff", () => {
  const listen = NetInfo.addEventListener as unknown as jest.Mock;
  const connected = { isConnected: true, isInternetReachable: true };
  let onNetInfo: ((state: object) => void) | null = null;

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    jest.spyOn(Math, "random").mockReturnValue(0.5);
    probe.mockResolvedValue("api_unreachable");
    // NetInfo calls a new listener at once with the current state, as the library does.
    (NetInfo.fetch as jest.Mock).mockResolvedValue(connected);
    listen.mockImplementation((handler: (state: object) => void) => {
      onNetInfo = handler;
      handler(connected);
      return () => {
        onNetInfo = null;
      };
    });
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
    jest.restoreAllMocks();
    listen.mockImplementation(() => () => {});
  });

  it("probes once at start although NetInfo reports twice", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(probe).toHaveBeenCalledTimes(1);
  });

  // Retry over the composer: a check now, past the loop's wait, whose answer the screen sees.
  it("rechecks at once with a fresh probe and sets what it finds", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).not.toBe("online");
    probe.mockResolvedValue("online");
    let found: string | undefined;
    await act(async () => {
      found = await values[values.length - 1].recheck();
    });
    expect(found).toBe("online");
    expect(probe).toHaveBeenCalledTimes(2);
    expect(status).toBe("online");
  });

  it("lets a newer check's answer stand over an older recheck's", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    let answerOlder: (value: "online") => void = () => {};
    probe
      .mockImplementationOnce(() => new Promise((resolve) => { answerOlder = resolve; }))
      .mockImplementationOnce(async () => "api_unreachable");
    let older: Promise<string> | undefined;
    await act(async () => {
      older = values[values.length - 1].recheck();
      await values[values.length - 1].recheck();
    });
    await act(async () => {
      answerOlder("online");
      await older;
    });
    // The caller and screen must agree even when the older result arrives last.
    await expect(older).resolves.toBe("api_unreachable");
    expect(status).toBe("api_unreachable");
  });

  it("does not settle a shared waiter from a superseded Wi-Fi probe", async () => {
    let old!: (result: "no_internet") => void;
    let latest!: (result: "online") => void;
    probe.mockImplementationOnce(() => new Promise((resolve) => { old = resolve; }))
      .mockImplementationOnce(() => new Promise((resolve) => { latest = resolve; }));
    await render(<Probe />);
    const seen = jest.fn();
    const waiting = values[values.length - 1].check().then(seen);
    await act(async () => { onNetInfo?.({ ...connected, type: "cellular" }); });
    await act(async () => { old("no_internet"); await flush(); });
    expect(seen).not.toHaveBeenCalled();
    await act(async () => { latest("online"); await waiting; });
    expect(seen).toHaveBeenCalledWith("online");
    expect(status).toBe("online");
  });

  // At the cap the waits spread over 48–60 s (54 s on average), so one more than a fixed minute.
  it("backs off to a minute: ten minutes of an unreachable API cost at most 16 probes", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    await elapse(10 * 60_000);
    expect(status).toBe("api_unreachable");
    // A fixed 1.5 s loop made about 400 here, each to /health and to Google.
    expect(probe.mock.calls.length).toBeLessThanOrEqual(16);
  });

  // A send waiting offline asks for 10 s waits, and lets go when it is sent or dropped: neither
  // starts the backoff over at 1.5 s, 3 s, 6 s.
  it("keeps the backoff where it was when a waiting send shortens the wait or lets go", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    await elapse(5 * 60_000); // deep in the one-minute waits
    const before = probe.mock.calls.length;
    let release: () => void = () => {};
    try {
      await act(async () => { release = prioritizeRecovery(10_000); await flush(); });
      await elapse(9_500); // one wait at the 10 s cap (9 s), not 1.5 s and 3 s
      expect(probe.mock.calls.length).toBe(before + 1);
      await elapse(9_000);
      expect(probe.mock.calls.length).toBe(before + 2);
      await act(async () => { release(); await flush(); });
      await elapse(9_000); // keep the earlier probe already due, even as the cap rises
      expect(probe.mock.calls.length).toBe(before + 3);
      await elapse(50_000);
      expect(probe.mock.calls.length).toBe(before + 3);
      await elapse(5_000);
      expect(probe.mock.calls.length).toBe(before + 4);
    } finally {
      release();
    }
  });

  it("starts the backoff over when the link changes", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    await elapse(5 * 60_000); // deep in the one-minute waits
    const before = probe.mock.calls.length;
    await act(async () => {
      onNetInfo?.({ ...connected, type: "cellular" });
      await flush();
    });
    await elapse(2_000);
    // The event's own probe, then the first 1.5 s retry.
    expect(probe.mock.calls.length).toBe(before + 2);
  });
});

describe("useNetworkStatus launch probe", () => {
  const addListener = AppState.addEventListener as unknown as jest.Mock;
  const defaultAddListener = addListener.getMockImplementation();
  const netInfoAdd = NetInfo.addEventListener as unknown as jest.Mock;
  const appHandlers = new Set<(state: string) => void>();
  let netInfoListener: ((state: object) => void) | null = null;
  const wifi = { type: "wifi", isConnected: true, isInternetReachable: null };

  const emit = async (state: object) => {
    await act(async () => {
      netInfoListener?.(state);
      await flush();
    });
  };

  beforeEach(() => {
    jest.clearAllMocks();
    values = [];
    appHandlers.clear();
    probe.mockResolvedValue("online");
    (NetInfo.fetch as jest.Mock).mockResolvedValue(wifi);
    // NetInfo hands every new subscriber the current report.
    netInfoAdd.mockImplementation((listener: (state: object) => void) => {
      netInfoListener = listener;
      void Promise.resolve().then(() => listener(wifi));
      return () => { netInfoListener = null; };
    });
    addListener.mockImplementation((event: string, handler: (state: string) => void) => {
      if (event !== "change") return { remove: jest.fn() };
      appHandlers.add(handler);
      return { remove: () => appHandlers.delete(handler) };
    });
  });
  afterEach(() => {
    addListener.mockImplementation(defaultAddListener);
    netInfoAdd.mockImplementation(() => () => {});
  });

  it("probes once at launch although NetInfo repeats its report", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(probe).toHaveBeenCalledTimes(1);

    // The reachability check settling, and the echo of the probe's own refresh.
    await emit({ ...wifi, isInternetReachable: true });
    await emit({ ...wifi, isInternetReachable: true });
    expect(probe).toHaveBeenCalledTimes(1);

    // A new link, or the OS saying the internet is gone, is worth a probe.
    await emit({ type: "cellular", isConnected: true, isInternetReachable: true });
    expect(probe).toHaveBeenCalledTimes(2);
    await emit({ type: "cellular", isConnected: true, isInternetReachable: false });
    expect(probe).toHaveBeenCalledTimes(3);
  });

  it("sends no probe for a return while the status is online", async () => {
    let answer!: (status: "online") => void;
    probe.mockImplementationOnce(() => new Promise((resolve) => { answer = resolve; }));
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(probe).toHaveBeenCalledTimes(1);

    const leaveAndReturn = async () => {
      await act(async () => {
        for (const state of ["background", "active"]) {
          for (const handler of [...appHandlers]) handler(state);
        }
        await flush();
      });
    };
    await leaveAndReturn();
    expect(probe).toHaveBeenCalledTimes(1);

    await act(async () => { answer("online"); await flush(); });
    // The return's own reads find an outage that began in the background (a failure asks
    // for a check); only a degraded status probes on a return.
    await leaveAndReturn();
    expect(probe).toHaveBeenCalledTimes(1);
  });

  it("does not probe for an iOS inactive blip, which never left the screen", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    const opened = probe.mock.calls.length;
    await act(async () => {
      for (const state of ["inactive", "active"]) {
        for (const handler of [...appHandlers]) handler(state);
      }
      await flush();
    });
    expect(probe).toHaveBeenCalledTimes(opened);
  });

  it("keeps \"No internet\" on a link that is up with nothing behind it", async () => {
    // A captive portal, or Wi-Fi with its upstream down. Each probe's own
    // NetInfo.refresh() repeats the report to every subscriber.
    const wifiNoInternet = { type: "wifi", isConnected: true, isInternetReachable: false };
    (NetInfo.fetch as jest.Mock).mockResolvedValue(wifiNoInternet);
    netInfoAdd.mockImplementation((listener: (state: object) => void) => {
      netInfoListener = listener;
      void Promise.resolve().then(() => listener(wifiNoInternet));
      return () => { netInfoListener = null; };
    });
    probe.mockImplementation(async () => {
      netInfoListener?.(wifiNoInternet);
      return "no_internet";
    });
    jest.useFakeTimers();
    try {
      await render(<Probe />);
      for (let tick = 0; tick < 6; tick += 1) {
        await act(async () => {
          jest.advanceTimersByTime(1_000);
          await flush();
        });
        expect(status).toBe("no_internet");
      }
    } finally {
      jest.useRealTimers();
    }
  });

  it("keeps offline sends waiting until the new link passes its probe", async () => {
    const airplane = { type: "none", isConnected: false, isInternetReachable: false };
    (NetInfo.fetch as jest.Mock).mockResolvedValue(airplane);
    netInfoAdd.mockImplementation((listener: (state: object) => void) => {
      netInfoListener = listener;
      return () => { netInfoListener = null; };
    });
    probe.mockResolvedValue("no_internet");
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("no_internet");

    probe.mockImplementation(() => new Promise(() => {}));
    await emit({ type: "wifi", isConnected: true, isInternetReachable: null });
    expect(status).toBe("no_internet");
  });

  it("probes a switch straight from one Wi-Fi network to another", async () => {
    const home = { ...wifi, details: { ipAddress: "192.168.1.20", isConnectionExpensive: false } };
    (NetInfo.fetch as jest.Mock).mockResolvedValue(home);
    netInfoAdd.mockImplementation((listener: (state: object) => void) => {
      netInfoListener = listener;
      return () => { netInfoListener = null; };
    });
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(probe).toHaveBeenCalledTimes(1);

    await emit(home);
    expect(probe).toHaveBeenCalledTimes(1);
    await emit({ ...wifi, details: { ipAddress: "10.0.0.7", isConnectionExpensive: false } });
    expect(probe).toHaveBeenCalledTimes(2);
  });

  it("keeps the same value when only the app's background state changes", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    const before = values[values.length - 1];
    await act(async () => {
      for (const handler of [...appHandlers]) handler("background");
      await flush();
    });
    expect(values[values.length - 1]).toBe(before);
    expect(before).toEqual({ isOffline: false, status: "online", recheck: expect.any(Function), check: expect.any(Function) });
  });
});

describe("useNetworkStatus reconnect signal", () => {
  const addListener = AppState.addEventListener as unknown as jest.Mock;
  const defaultAddListener = addListener.getMockImplementation();
  const netInfoAdd = NetInfo.addEventListener as unknown as jest.Mock;
  const appHandlers = new Set<(state: string) => void>();
  let netInfoListener: ((state: object) => void) | null = null;
  const airplane = { type: "none", isConnected: false, isInternetReachable: false };
  const setAppState = async (state: string) => {
    await act(async () => {
      for (const handler of [...appHandlers]) handler(state);
      await flush();
    });
  };

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    jest.spyOn(Math, "random").mockReturnValue(0.5);
    appHandlers.clear();
    (NetInfo.fetch as jest.Mock).mockResolvedValue(airplane);
    netInfoAdd.mockImplementation((listener: (state: object) => void) => {
      netInfoListener = listener;
      return () => { netInfoListener = null; };
    });
    addListener.mockImplementation((event: string, handler: (state: string) => void) => {
      if (event !== "change") return { remove: jest.fn() };
      appHandlers.add(handler);
      return { remove: () => appHandlers.delete(handler) };
    });
    probe.mockResolvedValue("api_unreachable");
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
    jest.restoreAllMocks();
    addListener.mockImplementation(defaultAddListener);
    netInfoAdd.mockImplementation(() => () => {});
  });

  // Airplane mode is news the OS gives at once: the screen says offline before any probe answers.
  it("says no internet as soon as the link drops, before the probe settles", async () => {
    (NetInfo.fetch as jest.Mock).mockResolvedValue({ type: "wifi", isConnected: true, isInternetReachable: true });
    probe.mockResolvedValue("online");
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("online");
    probe.mockReturnValue(new Promise(() => {}));
    await act(async () => {
      netInfoListener?.(airplane);
      await flush();
    });
    expect(status).toBe("no_internet");
  });

  // Turn lookups wait with waitForRecovery: paused while nothing could answer them (the phone with
  // no link, the app away), and woken the moment the API answers again, not at the end of their
  // wait. A failed public check on a live link (a proxy that blocks it) pauses nothing: the API
  // may still answer them (review of #3190).
  it("resumes recovery on a successful probe even without another NetInfo event", async () => {
    probe.mockResolvedValue("no_internet");
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(recoveryPaused.get()).toBe(true);
    let woke = false;
    void waitForRecovery(600_000, new AbortController().signal).then(() => { woke = true; });
    probe.mockResolvedValue("online");
    await elapse(10_000);
    await elapse(500);
    expect(recoveryPaused.get()).toBe(false);
    expect(woke).toBe(true);
  });

  it("pauses recovery waits with no link or in the background, and wakes them as the API comes back", async () => {
    probe.mockResolvedValue("no_internet");
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("no_internet");
    expect(recoveryPaused.get()).toBe(true);
    await act(async () => {
      netInfoListener?.({ type: "wifi", isConnected: true, isInternetReachable: null });
      await flush();
    });
    expect(status).toBe("no_internet"); // The public check still fails on this network.
    expect(recoveryPaused.get()).toBe(false);
    probe.mockResolvedValue("api_unreachable");
    await elapse(5_000);
    expect(status).toBe("api_unreachable");
    expect(recoveryPaused.get()).toBe(false);
    await setAppState("background");
    expect(recoveryPaused.get()).toBe(true);
    await setAppState("active");
    expect(recoveryPaused.get()).toBe(false);
    const controller = new AbortController();
    let woke = false;
    void waitForRecovery(600_000, controller.signal).then(() => { woke = true; });
    probe.mockResolvedValue("online");
    await elapse(10_000);
    expect(status).toBe("online");
    await elapse(500); // The wake is a 0 ms timer, ages before the waiter's own 600 s.
    expect(woke).toBe(true);
    controller.abort();
  });

  it("reports the API back once, when the check passes after failing", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("api_unreachable");
    expect(reportDisconnected).toHaveBeenCalledTimes(1);
    expect(reportReconnected).not.toHaveBeenCalled();

    await elapse(5_000);
    probe.mockResolvedValue("online");
    await elapse(10_000);
    expect(status).toBe("online");
    expect(reportReconnected).toHaveBeenCalledTimes(1);

    // Online stays online: link reports and returns are no reconnect.
    await act(async () => {
      netInfoListener?.({ type: "wifi", isConnected: true, isInternetReachable: true });
      await flush();
    });
    await setAppState("background");
    await setAppState("active");
    await elapse(60_000);
    expect(reportReconnected).toHaveBeenCalledTimes(1);
  });

  it("reports nothing for an outage that ends while the app is in the background", async () => {
    probe.mockResolvedValue("no_internet");
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("no_internet");

    await setAppState("background");
    probe.mockResolvedValue("online");
    await act(async () => {
      netInfoListener?.({ type: "wifi", isConnected: true, isInternetReachable: true });
      await flush();
    });
    expect(status).toBe("online");
    // Review of #3190: still noted, so a chat a screen covers reads on its return.
    expect(backSinceLost()).toBe(true);
    await setAppState("active");
    await elapse(60_000);
    expect(reportReconnected).not.toHaveBeenCalled();
  });

  it("reports an outage the return finds over, with the app on screen", async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    await setAppState("background");
    probe.mockResolvedValue("online");
    await setAppState("active");
    expect(status).toBe("online");
    expect(reportReconnected).toHaveBeenCalledTimes(1);
  });
});

describe("useNetworkStatus failed requests", () => {
  const addListener = AppState.addEventListener as unknown as jest.Mock;
  const defaultAddListener = addListener.getMockImplementation();
  const netInfoAdd = NetInfo.addEventListener as unknown as jest.Mock;
  const appHandlers = new Set<(state: string) => void>();
  const wifi = { type: "wifi", isConnected: true, isInternetReachable: true };
  const setAppState = async (state: string) => {
    await act(async () => {
      for (const handler of [...appHandlers]) handler(state);
      await flush();
    });
  };
  /** `count` requests that found no API, together. */
  const fail = async (count = 1) => {
    await act(async () => {
      for (let i = 0; i < count; i += 1) reportConnectionFailure();
      await flush();
    });
  };
  const launch = async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
  };

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    jest.spyOn(Math, "random").mockReturnValue(0.5); // the loop's first wait is 1.5 s
    appHandlers.clear();
    (NetInfo.fetch as jest.Mock).mockResolvedValue(wifi);
    netInfoAdd.mockImplementation(() => () => {});
    addListener.mockImplementation((event: string, handler: (state: string) => void) => {
      if (event !== "change") return { remove: jest.fn() };
      appHandlers.add(handler);
      return { remove: () => appHandlers.delete(handler) };
    });
    probe.mockResolvedValue("online");
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
    jest.restoreAllMocks();
    addListener.mockImplementation(defaultAddListener);
    (AppState as { currentState: unknown }).currentState = "active";
  });

  it("checks once for a burst of failures, the loop's first wait later, and shows the banner", async () => {
    await launch();
    expect(probe).toHaveBeenCalledTimes(1); // the launch's check
    probe.mockResolvedValue("api_unreachable");
    await fail(25);
    await elapse(1_000);
    await fail(25);
    expect(probe).toHaveBeenCalledTimes(1);
    await elapse(500);
    expect(probe).toHaveBeenCalledTimes(2);
    expect(status).toBe("api_unreachable");

    // The banner up, the loop checks (1.5 s, then 3 s later); failures add nothing.
    for (let at = 0; at < 6_000; at += 500) {
      await fail(4);
      await elapse(500);
    }
    expect(probe).toHaveBeenCalledTimes(4);
  });

  it("holds the next check off for a minute after one finds the API answering", async () => {
    await launch();
    await fail();
    await elapse(1_500);
    expect(probe).toHaveBeenCalledTimes(2);
    expect(status).toBe("online");

    // Everything the check reads answers (one route failing on its own): its reads keep
    // failing, one check a minute.
    for (let at = 0; at < 58_000; at += 2_000) {
      await fail();
      await elapse(2_000);
    }
    expect(probe).toHaveBeenCalledTimes(2);
    await elapse(2_000);
    await fail();
    await elapse(1_500);
    expect(probe).toHaveBeenCalledTimes(3);
  });

  // Review of the network audit: a return no longer probes when online, so the API gone down
  // while the app was away is found by the return's first failed read, quiet minute or not.
  it("checks the first failure after a return, inside the minute a check held off", async () => {
    await launch();
    await fail();
    await elapse(1_500);
    expect(probe).toHaveBeenCalledTimes(2);
    await setAppState("background");
    await elapse(20_000);
    await setAppState("active");
    probe.mockResolvedValue("api_unreachable");
    await fail();
    await elapse(1_500);
    expect(probe).toHaveBeenCalledTimes(3);
    expect(status).toBe("api_unreachable");
  });

  it("checks at once for the next outage after the banner clears", async () => {
    await launch();
    probe.mockResolvedValue("api_unreachable");
    await fail();
    await elapse(1_500);
    expect(status).toBe("api_unreachable");
    probe.mockResolvedValue("online");
    await elapse(1_500); // the loop's first retry finds the API back
    expect(status).toBe("online");
    const checks = probe.mock.calls.length;

    probe.mockResolvedValue("api_unreachable");
    await fail();
    await elapse(1_500);
    expect(probe).toHaveBeenCalledTimes(checks + 1);
    expect(status).toBe("api_unreachable");
  });

  it("starts nothing in the background, and calls off a check still waiting", async () => {
    await launch();
    await fail();
    await elapse(500);
    await setAppState("background");
    await elapse(5_000);
    await fail(10);
    await elapse(5_000);
    expect(probe).toHaveBeenCalledTimes(1);

    await setAppState("active");
    expect(probe).toHaveBeenCalledTimes(1); // online: the return checks nothing by itself
    await fail();
    await elapse(1_500);
    expect(probe).toHaveBeenCalledTimes(2);
  });

  // Review of #3190: the launch's own check went out from the background too.
  it("starts nothing for a launch in the background until the app comes forward", async () => {
    (AppState as { currentState: unknown }).currentState = "background";
    await launch();
    await fail(10);
    await elapse(5_000);
    expect(probe).not.toHaveBeenCalled();

    (AppState as { currentState: unknown }).currentState = "active";
    await setAppState("active");
    expect(probe).toHaveBeenCalledTimes(1); // the launch's check, owed until now
  });
});

describe("useNetworkStatus answered requests", () => {
  const wifi = { type: "wifi", isConnected: true, isInternetReachable: true };
  const addListener = AppState.addEventListener as unknown as jest.Mock;
  const defaultAddListener = addListener.getMockImplementation();
  const appHandlers = new Set<(state: string) => void>();
  const setAppState = async (state: string) => {
    await act(async () => {
      for (const handler of [...appHandlers]) handler(state);
      await flush();
    });
  };
  /** Our API answered `count` requests sent at `sentAt`. */
  const answer = async (sentAt: number, count = 1) => {
    await act(async () => {
      for (let i = 0; i < count; i += 1) reportConnectionAnswered(sentAt);
      await flush();
    });
  };
  /** Launch with the API out: the banner shows. */
  const launchIntoOutage = async () => {
    await render(<Probe />);
    await act(async () => { await flush(); });
    expect(status).toBe("api_unreachable");
  };

  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    jest.spyOn(Math, "random").mockReturnValue(0.5);
    appHandlers.clear();
    (NetInfo.fetch as jest.Mock).mockResolvedValue(wifi);
    addListener.mockImplementation((event: string, handler: (state: string) => void) => {
      if (event !== "change") return { remove: jest.fn() };
      appHandlers.add(handler);
      return { remove: () => appHandlers.delete(handler) };
    });
    probe.mockResolvedValue("api_unreachable");
  });
  afterEach(() => {
    jest.clearAllTimers();
    jest.useRealTimers();
    jest.restoreAllMocks();
    addListener.mockImplementation(defaultAddListener);
    (AppState as { currentState: unknown }).currentState = "active";
  });

  it("clears the banner at the first answer to a request sent since, with one reconnect", async () => {
    await launchIntoOutage();
    await elapse(1_000);
    const checks = probe.mock.calls.length;
    await answer(Date.now(), 30);
    expect(status).toBe("online");
    expect(reportReconnected).toHaveBeenCalledTimes(1);
    // Nothing more is checked: the loop stopped with the banner.
    await elapse(60_000);
    expect(probe).toHaveBeenCalledTimes(checks);
    expect(reportReconnected).toHaveBeenCalledTimes(1);
  });

  it("keeps the banner for an answer to a request sent before the outage was seen", async () => {
    probe.mockResolvedValue("online");
    await render(<Probe />);
    await act(async () => { await flush(); });
    const sentBefore = Date.now();
    await elapse(500);
    probe.mockResolvedValue("api_unreachable");
    await act(async () => {
      reportConnectionFailure();
      await flush();
    });
    await elapse(1_500);
    expect(status).toBe("api_unreachable");
    await answer(sentBefore);
    expect(status).toBe("api_unreachable");
    expect(reportReconnected).not.toHaveBeenCalled();
  });

  it("lets no check already on its way bring the banner back", async () => {
    await launchIntoOutage();
    let settle: (next: "api_unreachable") => void = () => {};
    probe.mockImplementation(() => new Promise((resolve) => { settle = resolve; }));
    await elapse(1_500); // the loop's check goes out, and waits
    await answer(Date.now());
    expect(status).toBe("online");

    // A failure soon after gets a check of its own, not the answer of the one still out.
    probe.mockResolvedValue("online");
    await act(async () => {
      reportConnectionFailure();
      await flush();
    });
    await elapse(1_500);
    await act(async () => {
      settle("api_unreachable");
      await flush();
    });
    expect(status).toBe("online");
  });

  it("clears nothing in the background; the return checks as before", async () => {
    await launchIntoOutage();
    await setAppState("background");
    await answer(Date.now());
    expect(status).toBe("api_unreachable");
    probe.mockResolvedValue("online");
    await setAppState("active");
    expect(status).toBe("online");
    expect(reportReconnected).toHaveBeenCalledTimes(1);
  });
});

describe("retryDelayMs", () => {
  it("doubles from 1.5 s to a one-minute cap", () => {
    const exact = () => 0.5;
    expect([0, 1, 2, 3, 4, 5, 6, 10].map((n) => retryDelayMs(n, exact))).toEqual([
      1_500, 3_000, 6_000, 12_000, 24_000, 48_000, 54_000, 54_000,
    ]);
  });

  it("spreads waits at the cap instead of putting half of them on it", () => {
    const waits = [0.5, 0.6, 0.8, 0.99].map((r) => retryDelayMs(8, () => r));
    expect(new Set(waits).size).toBe(4);
    expect(Math.max(...waits)).toBeLessThanOrEqual(60_000);
  });

  it("spreads waits without exceeding the activity cap", () => {
    expect(retryDelayMs(6, () => 0)).toBe(48_000);
    expect(retryDelayMs(6, () => 1)).toBe(60_000);
    expect(retryDelayMs(6, () => 1, 10_000)).toBe(10_000);
  });
});
