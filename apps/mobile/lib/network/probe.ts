import NetInfo from "@react-native-community/netinfo";

import { withDeadline } from "@/lib/api/deadline";
import { reportFailure } from "@/lib/sentry";
import { checkHealth } from "@/lib/api/connectivity";

/** Tiny captive-portal style check — proves the device has a working uplink
 * even when our API host is unreachable (wrong LAN IP, API down, etc.). */
const PUBLIC_REACHABILITY_URL = "https://clients3.google.com/generate_204";
const PUBLIC_PROBE_DELAY_MS = 800;
const CONNECTIVITY_PROBE_TIMEOUT_MS = 3_500;

export type ConnectivityStatus = "online" | "no_internet" | "api_unreachable";

let netInfoConfigured = false;

/** Our own probe decides reachability. NetInfo's would add a HEAD to Google every 60 s (5 s
 * while unreachable) and one on every refresh. Call once, before subscribing. */
export function configureNetInfo(): void {
  if (netInfoConfigured) return;
  netInfoConfigured = true;
  NetInfo.configure({ reachabilityShouldRun: () => false });
}

export async function checkPublicReachability(timeoutMs = 3_000, stop?: AbortSignal): Promise<boolean> {
  return withDeadline(timeoutMs, stop, async (signal) => {
    const res = await fetch(PUBLIC_REACHABILITY_URL, { cache: "no-store", signal });
    return res.status === 204 && !res.redirected && (!res.url || res.url === PUBLIC_REACHABILITY_URL);
  }).catch(() => false);
}

/** API health wins: if Recall is up, we are online even when generate_204 is blocked. */
export function classifyConnectivity(apiOk: boolean, publicOk: boolean): ConnectivityStatus {
  if (apiOk) return "online";
  if (publicOk) return "api_unreachable";
  return "no_internet";
}

/** Refresh the OS hint concurrently. Only slow or failed health checks need a public probe. */
export async function resolveConnectivity(): Promise<ConnectivityStatus> {
  void NetInfo.refresh().catch((error: unknown) => reportFailure("connection_check", error));
  const stop = new AbortController();
  let internet: Promise<boolean> | undefined;
  const start = () => internet ??= checkPublicReachability(CONNECTIVITY_PROBE_TIMEOUT_MS, stop.signal);
  const timer = setTimeout(start, PUBLIC_PROBE_DELAY_MS);
  try {
    if (await withDeadline(CONNECTIVITY_PROBE_TIMEOUT_MS, undefined,
      () => checkHealth(CONNECTIVITY_PROBE_TIMEOUT_MS)).catch(() => false)) return "online";
    return classifyConnectivity(false, await start());
  } finally {
    clearTimeout(timer);
    stop.abort();
  }
}
