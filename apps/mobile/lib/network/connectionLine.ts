import { isServerUnreachable } from "@/lib/api/deadline";
import { UNAVAILABLE_STATUSES } from "@/lib/api/errorBody";
import type { ConnectivityStatus } from "@/lib/network/probe";
import { reportFailure } from "@/lib/sentry";

/**
 * Why the connection is down, for the login screen's quiet line, the chat's offline card
 * (`ChatOfflineFoot`) and a failed launch (`AuthLoadingShell`, with its longer `offline` line), and
 * nothing online: a lost connection is never a popup (owner, 2026-12-07).
 */
export function connectionLineKey(
  status: ConnectivityStatus,
  offline = "common.no_internet",
): string | undefined {
  if (status === "no_internet") return offline;
  if (status === "api_unreachable") return "common.api_unreachable";
  return undefined;
}

type ConnectionCheck = () => Promise<ConnectivityStatus>;
/** `inPlace`: the failure was a read the reader started where they are (an older page), so
 * saying it moves nothing; anything else is brought into view. */
type SayWhere = { inPlace: boolean };
type SayDown = (found: ConnectivityStatus, where: SayWhere) => void;

let check: ConnectionCheck | null = null;
let sayDown: SayDown | null = null;

/** `NetworkProvider` registers its check here (`useNetworkStatus`'s `check`: the next probe's
 * answer, one probe for a burst), the one `sayUnlessConnectionDown` asks; the last mounted wins. */
export function registerConnectionCheck(next: ConnectionCheck): () => void {
  check = next;
  return () => {
    if (check === next) check = null;
  };
}

/** The chat registers its offline card here (`useOfflineRetry`): a failure the connection
 * caused is said there, where the user tried, and not as a popup; the last mounted wins. It is
 * handed what the check found, which the screen has not read yet. */
export function registerConnectionDownNotice(next: SayDown): () => void {
  sayDown = next;
  return () => {
    if (sayDown === next) sayDown = null;
  };
}

/**
 * No answer from Raylem: offline, a dropped connection, past a deadline, or the gateway's
 * 502–504 the API client counts as a connection failure too (`UNAVAILABLE_STATUSES`).
 */
export function gotNoAnswer(error: unknown): boolean {
  if (isServerUnreachable(error)) return true;
  const status = error && typeof error === "object" && "status" in error ? error.status : null;
  return typeof status === "number" && UNAVAILABLE_STATUSES.has(status);
}

/**
 * Says a failure, unless the connection caused it. A request that got no answer checks the
 * connection first (`sayUnlessConnectionDown`); any other failure is said at once.
 */
export function sayUnlessOffline(error: unknown, say: () => void, where: SayWhere = { inPlace: false }): void {
  if (gotNoAnswer(error)) sayUnlessConnectionDown(say, where);
  else say();
}

/**
 * A failure that got no answer: the connection is checked first. Found down, the chat's offline
 * card says so (the login screen's line, there) and nothing pops up; found up (or no check
 * mounted), it is said.
 */
export function sayUnlessConnectionDown(say: () => void, where: SayWhere = { inPlace: false }): void {
  const run = check;
  if (!run) {
    say();
    return;
  }
  void run().then((status) => {
    if (status === "online") say();
    else sayDown?.(status, where);
  }, say);
}

/**
 * The words for a request that got no answer where no offline card says it (the Library, the
 * Memory pages, a picture's failure): the connection is checked first, so an offline phone is
 * told it is offline ("No internet connection…"), and only an online one that Raylem did not
 * answer.
 */
export async function noAnswerKey(): Promise<"common.offline_try_again" | "common.unreachable"> {
  let status: ConnectivityStatus = "online";
  try {
    if (check) status = await check();
  } catch (error) {
    reportFailure("connection_check", error);
  }
  return status === "no_internet" ? "common.offline_try_again" : "common.unreachable";
}
