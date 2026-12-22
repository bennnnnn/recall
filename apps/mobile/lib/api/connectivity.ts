import { getApiUrl } from "@/lib/config";

import { withDeadline } from "@/lib/api/deadline";
import { apiUrl } from "@/lib/api/client";
import { apiPath } from "@/lib/api/path";
import { newRequestId, REQUEST_ID_HEADER } from "@/lib/api/requestId";

export function chatWebSocketUrl(chatId: string) {
  const base = getApiUrl().replace(/^http/, "ws");
  return `${base}${apiPath`/ws/chats/${chatId}`}`;
}

/** Live talk's socket for a chat: the user's turns go up, the reply's voice comes down. */
export function liveTalkWebSocketUrl(chatId: string) {
  const base = getApiUrl().replace(/^http/, "ws");
  return `${base}${apiPath`/ws/live-talk/${chatId}`}`;
}

const ORIGIN = /^([a-z][a-z0-9+.-]*):\/\/([^/?#]*)/i;

/** An address with its scheme and host lower-cased and the scheme's default port dropped, as a
 * native stack reports it (React Native's `URL` is too partial to do this). */
function normalisedUrl(url: string): string {
  return url.replace(ORIGIN, (_all, scheme: string, host: string) => {
    const lower = scheme.toLowerCase();
    const port = lower === "https" ? ":443" : lower === "http" ? ":80" : null;
    const name = host.toLowerCase();
    return `${lower}://${port && name.endsWith(port) ? name.slice(0, -port.length) : name}`;
  });
}

/** `https://Api.example.app:443/x` answered as `https://api.example.app/x` is no redirect. */
function sameUrl(found: string, asked: string): boolean {
  return normalisedUrl(found) === normalisedUrl(asked);
}

/**
 * Whether the API can serve: its database and Redis answer too. /health is liveness only and
 * answered 200 through their outage while every read failed, so the check found "online": no
 * banner, and nothing read again when the outage ended. The server keeps this answer a few
 * seconds, however many phones ask.
 */
export async function checkHealth(timeoutMs = 4000): Promise<boolean> {
  return withDeadline(timeoutMs, undefined, async (signal) => {
    const read = (path: string) => fetch(apiUrl(path), {
      signal, cache: "no-store", headers: { [REQUEST_ID_HEADER]: newRequestId() },
    });
    const redirected = (response: Response, path: string) =>
      response.redirected || (!!response.url && !sameUrl(response.url, apiUrl(path)));
    let response = await read("/health/dependencies");
    if (redirected(response, "/health/dependencies")) return false;
    // Older deployments have only /health. A 404 by itself proves nothing.
    if (response.status === 404 && !signal.aborted) {
      response = await read("/health");
      if (redirected(response, "/health")) return false;
    }
    if (response.status !== 200 || response.headers?.get("content-type")?.toLowerCase().includes("text/html")) return false;
    const body: unknown = await response.json();
    return !!body && typeof body === "object" && "status" in body && body.status === "ok";
  }).catch(() => false);
}
