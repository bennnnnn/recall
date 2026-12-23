/**
 * A forced update: the API no longer serves this build. Once the owner sets the oldest
 * version it serves, every call from an older one is refused with HTTP 426
 * `{"detail": {"code": "update_required", "app_store_url", "play_store_url", …}}`
 * (apps/api/app/core/app_version_gate.py). Every call to the API hands such an answer here
 * (lib/api/client.ts), and the root layout then shows only "Update Raylem" with this
 * phone's store link (components/UpdateRequired.tsx): nothing else this build does can work.
 * It lasts until the app is closed; the next launch asks again. A native transfer (a download
 * straight to disk) hands back only its status: the next call shows the screen.
 */
import { readErrorBody } from "@/lib/api/errorBody";
import { createValueStore } from "@/lib/listenerSet";
import { reportFailure } from "@/lib/sentry";

const UPDATE_REQUIRED_STATUS = 426;
export const UPDATE_REQUIRED_CODE = "update_required";

/** Each store's listing, as the refusal names it; null when it names none. */
export type StoreLinks = { appStore: string | null; playStore: string | null };

const required = createValueStore<StoreLinks | null>(null);

/** An https address with a host: `https://` alone opens nothing. */
function storePage(value: unknown): string | null {
  return typeof value === "string" && /^https:\/\/[^/?#\s]/.test(value) ? value : null;
}

/** A refused call's body: one naming `update_required` shows the update screen. A later
 * refusal changes nothing, unless the screen has no store link yet and it names one. */
export function noteUpdateRequired(body: string): void {
  const { code, fields } = readErrorBody(body);
  if (code !== UPDATE_REQUIRED_CODE) return;
  const shown = required.get();
  if (shown && (shown.appStore || shown.playStore)) return;
  const links = { appStore: storePage(fields.app_store_url), playStore: storePage(fields.play_store_url) };
  if (!shown || links.appStore || links.playStore) required.set(links);
}

/** Reads a 426's body without taking the caller's: it is read again for the error it throws. */
export async function readUpdateRequired(response: Response): Promise<void> {
  if (response.status !== UPDATE_REQUIRED_STATUS) return;
  try {
    noteUpdateRequired(await response.clone().text());
  } catch (error) {
    // The caller still gets its refusal; the next call shows the screen.
    reportFailure("update_required", error);
  }
}

/** The store links once the API refused this build, else null (read with useSyncExternalStore). */
export const updateRequiredLinks = required.get;
export const subscribeUpdateRequired = required.subscribe;
/** Tests: back to a build the API serves. */
export const resetUpdateRequiredForTest = required.reset;
