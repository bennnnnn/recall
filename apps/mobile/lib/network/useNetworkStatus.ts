import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore, type Dispatch, type SetStateAction } from "react";
import { AppState, type AppStateStatus } from "react-native";
import NetInfo, { type NetInfoState } from "@react-native-community/netinfo";

import { onConnectionAnswered, onConnectionFailure } from "@/lib/api/connectionFailures";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { useLatestRef } from "@/lib/latestRef";
import { recoveryInterval, recoveryPaused, recoveryResumed } from "@/lib/network/recovery";
import { isNetworkOffline } from "@/lib/network/status";
import { noteBack } from "@/lib/network/outage";
import { connectionLostAt, reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";
import {
  configureNetInfo,
  resolveConnectivity,
  type ConnectivityStatus,
} from "@/lib/network/probe";

const FIRST_RETRY_MS = 1_500;
const MAX_RETRY_MS = 60_000;
const RETRY_JITTER = 0.2;
/** A failure's check waits this long for a probe already due (the failure check's, the loop's)
 * before it starts one: a burst of failures still makes one probe. */
const CHECK_WAIT_MS = 2_000;
/** After a check failed requests asked for found the API answering, the next waits this long. */
const FAILURE_CHECK_QUIET_MS = MAX_RETRY_MS;

/**
 * The wait before degraded probe `attempt` (from 0): 1.5 s doubling to a minute, ±20%, and
 * at the cap spread over its lower 20% (clipping ±20% at the cap put half the phones on it,
 * in step). A fixed 1.5 s loop sent every foreground phone to /health 40 times a minute, in
 * step, for as long as the API looked down: just when it was recovering.
 */
export function retryDelayMs(attempt: number, random: () => number = Math.random, cap = MAX_RETRY_MS): number {
  const base = Math.min(cap, FIRST_RETRY_MS * 2 ** attempt);
  const low = base * (1 - RETRY_JITTER);
  const high = Math.min(cap, base * (1 + RETRY_JITTER));
  return Math.round(low + (high - low) * random());
}

/**
 * While `probing`, probe again after each backoff wait, capped at `cap`. How far the backoff has
 * gone starts over only when probing starts (a new outage, the app back on screen) or with a new
 * `epoch` (a new link, a return): a change of `cap` (a send waiting, a turn lookup, leaving the
 * chat) re-times the current wait.
 */
function useDegradedProbes(probing: boolean, epoch: number, probe: () => Promise<ConnectivityStatus>, cap: number) {
  const attempt = useRef(0);
  const dueAt = useRef(Infinity);
  useEffect(() => { attempt.current = 0; dueAt.current = Infinity; }, [probing, epoch]);
  useEffect(() => {
    if (!probing) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const waitThenProbe = () => {
      const now = Date.now();
      dueAt.current = Math.min(dueAt.current, now + retryDelayMs(attempt.current, Math.random, cap));
      timer = setTimeout(() => {
        dueAt.current = Infinity;
        void probe().then((next) => {
          if (cancelled || next === "online") return;
          attempt.current += 1;
          waitThenProbe();
        });
      }, Math.max(0, dueAt.current - now));
    };
    waitThenProbe();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [probing, epoch, probe, cap]);
}

/**
 * The address the link has, where the OS gives it without extra permission
 * (Wi-Fi and Ethernet): a switch straight from one Wi-Fi network to another
 * is a new link, though its type stays "wifi".
 */
function linkAddress(state: NetInfoState): string {
  const details = state.details;
  const address = details && "ipAddress" in details ? details.ipAddress : null;
  return typeof address === "string" ? address : "";
}

// A request that found no API (lib/api/connectionFailures.ts) asks for a check: an outage
// that began with the app open showed no banner until a network change or a return, and the
// list on screen was not read again when it ended. A burst of failures waits for one check,
// the loop's first wait later. A check that finds the API answering (its database and Redis
// too: a route failing on its own) holds the next off for a minute; one that finds an outage
// (a dependency's too, lib/api/connectivity.ts) hands over to the loop, and once it is back
// online the next failure is a new outage. In the background nothing checks, and the
// background ends the quiet minute.
function useFailureChecks(
  degraded: boolean,
  inBackground: boolean,
  runProbe: (fresh: boolean) => void,
): void {
  const quietUntil = useRef(0);
  useEffect(() => {
    // Degraded, or in the background: the next failure is news. A return no longer probes when
    // online, so its first failed read is the check, quiet window or not.
    if (degraded || inBackground) quietUntil.current = 0;
    if (degraded || inBackground) return;
    let timer: ReturnType<typeof setTimeout> | null = null;
    const stopFailures = onConnectionFailure(() => {
      if (timer || Date.now() < quietUntil.current) return;
      timer = setTimeout(() => {
        timer = null;
        quietUntil.current = Date.now() + FAILURE_CHECK_QUIET_MS;
        runProbe(false);
      }, retryDelayMs(0));
    });
    return () => {
      stopFailures();
      if (timer) clearTimeout(timer);
    };
  }, [degraded, inBackground, runProbe]);
}

/**
 * A request our API answered, sent after the outage was seen, is the API back (`clear`): the
 * status cleared at the loop's next check, up to a minute later, over a reply that had landed. A
 * check still on its way says nothing newer. One sent before the outage was seen proves nothing.
 */
function useAnswerClears(degraded: boolean, inBackground: boolean, clear: () => void): void {
  const clearRef = useLatestRef(clear);
  useEffect(() => {
    if (!degraded || inBackground) return;
    return onConnectionAnswered((sentAt) => {
      if (sentAt > connectionLostAt()) clearRef.current();
    });
  }, [degraded, inBackground, clearRef]);
}

/**
 * Failures that got no answer, waiting for the next probe's answer (`check`): whoever starts it.
 * None due within CHECK_WAIT_MS (a quiet minute, an abort no failure check heard of), `start` runs.
 */
function useProbeWaiters() {
  const waiters = useRef(new Set<(status: ConnectivityStatus) => void>());
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);
  const settle = useCallback((status: ConnectivityStatus): ConnectivityStatus => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    for (const answer of [...waiters.current]) answer(status);
    return status;
  }, []);
  const wait = useCallback((start: () => void) => new Promise<ConnectivityStatus>((resolve) => {
    const answer = (next: ConnectivityStatus) => {
      waiters.current.delete(answer);
      resolve(next);
    };
    waiters.current.add(answer);
    timer.current ??= setTimeout(() => {
      timer.current = null;
      start();
    }, CHECK_WAIT_MS);
  }), []);
  return { settle, wait };
}

type NetworkStatus = {
  isOffline: boolean;
  status: ConnectivityStatus;
  recheck: () => Promise<ConnectivityStatus>;
  /** The next probe's answer, for a failure that got no answer (`lib/network/connectionLine.ts`). */
  check: () => Promise<ConnectivityStatus>;
};

/** A superseded request follows its replacement, including manual callers and waiters. */
function useProbes(
  statusRef: { current: ConnectivityStatus },
  setStatus: (value: ConnectivityStatus) => void,
  settle: (value: ConnectivityStatus) => ConnectivityStatus,
) {
  const current = useRef<Promise<ConnectivityStatus> | null>(null);
  const publish = useCallback((next: ConnectivityStatus) => {
    current.current = null;
    statusRef.current = next;
    setStatus(next);
    return settle(next);
  }, [statusRef, setStatus, settle]);
  const probe = useCallback((fresh = false): Promise<ConnectivityStatus> => {
    if (!fresh && current.current) return current.current;
    const run: Promise<ConnectivityStatus> = resolveConnectivity().then((next) =>
      current.current === run ? publish(next) : current.current ?? statusRef.current);
    current.current = run;
    return run;
  }, [publish, statusRef]);
  useEffect(() => () => { current.current = null; }, []);
  return { probe, publish };
}

/** NetInfo's link reports and the app's returns: each news a check. */
function useLinkAndReturns({ runProbe, statusRef, setStatus, setLinkDown, setRetryEpoch, setInBackground }: {
  runProbe: (fresh: boolean) => void;
  statusRef: { current: ConnectivityStatus };
  setStatus: (status: ConnectivityStatus) => void;
  setLinkDown: (down: boolean) => void;
  setRetryEpoch: Dispatch<SetStateAction<number>>;
  setInBackground: (away: boolean) => void;
}) {
  useEffect(() => {
    configureNetInfo();
    // NetInfo repeats its report: once per subscription at launch, and again
    // after each probe's own refresh. Only a change of link, or the OS saying
    // the internet is unreachable, is news; its reachability check settling
    // to "reachable" just after launch is not.
    let active = true;
    let lastLink: string | null = null;
    // A link reported while the app is away (a launch in the background) is checked on its return.
    let owed = false;
    const onNetInfo = (state: NetInfoState) => {
      setLinkDown(state.isConnected === false);
      const offline = isNetworkOffline(state);
      const link = `${state.type}:${offline}:${state.isInternetReachable === false}:${linkAddress(state)}`;
      if (link === lastLink) return;
      // A new link alone does not prove the API is reachable.
      lastLink = link;
      if (state.isConnected === false) {
        statusRef.current = "no_internet";
        setStatus("no_internet");
      }
      setRetryEpoch((epoch) => epoch + 1);
      if (AppState.currentState === "background") owed = true;
      else runProbe(true);
    };

    void NetInfo.fetch().then((state) => { if (active && !lastLink) onNetInfo(state); });
    const unsubscribe = NetInfo.addEventListener(onNetInfo);

    // A return probes only while degraded (a stale "No internet" clears); online, its own reads
    // find an outage (a failed one asks for a check, `useFailureChecks`). An iOS blip is no return.
    const onAppState = (next: AppStateStatus, returned: boolean) => {
      setInBackground(next === "background");
      if (returned) {
        setRetryEpoch((epoch) => epoch + 1);
        const fresh = owed;
        owed = false;
        if (fresh || statusRef.current !== "online") runProbe(fresh);
      }
    };
    const stopAppState = onAppStateChange(onAppState);

    return () => {
      active = false;
      unsubscribe();
      stopAppState();
    };
  }, [runProbe, statusRef, setStatus, setLinkDown, setRetryEpoch, setInBackground]);
}

export function useNetworkStatus(): NetworkStatus {
  const [status, setStatus] = useState<ConnectivityStatus>("online");
  // The status a return reads (the AppState listener is set up once).
  const statusRef = useLatestRef(status);
  // The degraded-state loop finds the connection back for the screen (a Retry, a
  // list read again); it pauses in the background and the return to "active" probes straight away. A launch in the
  // background (a push, a background task) starts there.
  const [inBackground, setInBackground] = useState(() => AppState.currentState === "background");
  // A link change or a return to the app starts the backoff over.
  const [retryEpoch, setRetryEpoch] = useState(0);
  // The OS says the phone has no link at all (no Wi-Fi, no mobile data).
  const [linkDown, setLinkDown] = useState(false);
  const { settle, wait } = useProbeWaiters();
  const { probe, publish } = useProbes(statusRef, setStatus, settle);
  const runProbe = useCallback((fresh: boolean) => { void probe(fresh); }, [probe]);
  useLinkAndReturns({ runProbe, statusRef, setStatus, setLinkDown, setRetryEpoch, setInBackground });

  // While degraded, keep probing so a reconnect is seen even when NetInfo
  // never emits an "online" event, backing off between probes.
  const degraded = status !== "online";
  const cap = useSyncExternalStore(recoveryInterval.subscribe, recoveryInterval.get);
  // Only the OS's word that the phone has no link pauses recovery, or the app away: a 503 or a
  // blocked public check (a school proxy) does not, and a probe's "online" outranks a stale
  // offline report (review of #3190). Declared first: timers resume before recoveryResumed.
  useEffect(() => recoveryPaused.set((linkDown && degraded) || inBackground), [linkDown, degraded, inBackground]);
  useEffect(() => () => recoveryPaused.set(false), []);
  useDegradedProbes(degraded && !inBackground, retryEpoch, probe, cap);

  useFailureChecks(degraded, inBackground, runProbe);

  useAnswerClears(degraded, inBackground, () => { publish("online"); });

  // The API answering again: the list on screen is read again (lib/network/reconnectRefresh.ts). Back
  // while the app is in the background, the return reads what every return does.
  const wasDegraded = useRef(false);
  useEffect(() => {
    if (degraded) {
      if (!wasDegraded.current) reportDisconnected();
      wasDegraded.current = true;
    } else if (wasDegraded.current) {
      wasDegraded.current = false;
      if (!inBackground) { recoveryResumed.emit(); reportReconnected(); }
      // Back while away: nothing is read now, but a chat a screen covers reads on its return
      // (review of #3190).
      else noteBack();
    }
  }, [degraded, inBackground]);

  // A Retry the user tapped checks at once, past the loop's wait.
  const recheck = useCallback(() => probe(true), [probe]);
  const check = useCallback(() => wait(() => runProbe(false)), [wait, runProbe]);
  // Going to the background and back changes nothing a reader sees.
  return useMemo(() => ({ isOffline: status !== "online", status, recheck, check }), [status, recheck, check]);
}
