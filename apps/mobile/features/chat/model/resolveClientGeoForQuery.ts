import { getSessionGeneration } from "@/lib/auth/session";
import type { ClientGeo } from "@/features/chat/model/clientGeo";
import { hasLocationPermission, requestDeviceGeo } from "@/lib/deviceLocation";
import { isAmbiguousLocalPlacesQuery, isGeoQuery } from "@/lib/places/localPlacesQuery";
import { recentSyncAt, recordSync } from "@/lib/storage/syncRecords";
import { tokenSubject } from "@/lib/auth/tokenSubject";
import { alertDialog, offerSettings } from "@/ui/overlay/dialogs";
import type { Translate } from "@/lib/i18n/translate";

type ClientGeoResolveResult =
  | { ok: true; clientGeo: ClientGeo | null }
  | { ok: false };

type LocationPatch = { location?: string | null; location_enabled?: true };

type PersistLocation = (patch: LocationPatch) => Promise<void>;

export function queryNeedsClientGeo(queryText: string): boolean {
  return Boolean(
    queryText &&
      isGeoQuery(queryText) &&
      !isAmbiguousLocalPlacesQuery(queryText),
  );
}

function formatCoordLabel(latitude: number, longitude: number): string {
  return `${latitude.toFixed(4)}, ${longitude.toFixed(4)}`;
}

/**
 * The account's Location switch as the server last said it. Never chosen (null on the
 * server) asks through the system sheet; off is the user's own choice in Data controls;
 * "unknown" before the server has said (the launch cache holds no switch).
 */
export type LocationSwitch = "on" | "off" | "never_chosen" | "unknown";

export function locationSwitchOf(enabled: boolean | null | undefined, confirmed: boolean): LocationSwitch {
  if (!confirmed) return "unknown";
  if (enabled === true) return "on";
  return enabled === false ? "off" : "never_chosen";
}

/**
 * What a fix saves to the profile. Only the user turns Location on: their Allow on the
 * system sheet, or a fix for a switch never chosen (the flow before there was a choice).
 * One that is on keeps its place fresh; a switch not yet read saves nothing.
 */
function locationPatch(locationSwitch: LocationSwitch, justAllowed: boolean, place: string | null): LocationPatch | null {
  const named = place ? { location: place } : {};
  if (locationSwitch === "never_chosen" || justAllowed) return { ...named, location_enabled: true };
  return locationSwitch === "on" && place ? named : null;
}

/**
 * How long the place a fix saved answers the account's location questions by itself.
 * The server reads the saved place when a turn brings none; a GPS fix, a reverse
 * geocode and a profile save on every places question cost battery and a request
 * each time (2026-11-08). Fifteen minutes is a short drive across town.
 */
const SAVED_PLACE_FRESH_MS = 15 * 60_000;

/**
 * Location is on, a fix saved the account's place within `SAVED_PLACE_FRESH_MS`, and the
 * phone may still read its location. Turned off in iOS Settings since, the saved place is
 * no longer the phone's: the read below offers Settings (review, 2026-11-09).
 */
async function savedPlaceIsFresh(locationSwitch: LocationSwitch, account: string | null): Promise<boolean> {
  if (locationSwitch !== "on" || !account) return false;
  if ((await recentSyncAt("location", account, SAVED_PLACE_FRESH_MS)) === null) return false;
  return hasLocationPermission();
}

/** The account's place is the phone's as of now, for `savedPlaceIsFresh` (and the hourly sync, `useLocationSync`). */
function noteSavedPlace(account: string | null): void {
  if (!account) return;
  recordSync("location", account).catch(() => {
    // Unrecorded, the next location question reads the phone again: one more fix.
    console.warn("[location] saved place not recorded");
  });
}

/**
 * Saves a fix's place to the profile. The server reads a fix only from a user whose
 * Location is on, so a save that turns it on is waited for; one that keeps an on switch's
 * place fresh goes on in the background. The place counts as recent only once its save
 * lands: a failed one is read again next time.
 */
async function saveFixPlace(patch: LocationPatch, persist: PersistLocation, account: string | null): Promise<void> {
  const session = getSessionGeneration();
  // A save for an account signed out meanwhile resolves without saving anything.
  const saving = persist(patch).then(() => {
    if (patch.location && session === getSessionGeneration()) noteSavedPlace(account);
  });
  if (patch.location_enabled) return saving;
  saving.catch(() => {
    // The turn has its fix; the profile keeps its last place until the next read.
    console.warn("[location] place not saved");
  });
}

/**
 * The phone said no while Location is on, or may be (`unknown`: the server has not said
 * yet): the saved place is not the phone's to give now, and a turn sent without a fix would
 * be answered from it (the server's fallback). It is cleared first, as the sync on opening
 * clears it after a denial (`useLocationSync`). Off, the server uses no place; never chosen,
 * none was saved.
 */
async function forgetSavedPlace(locationSwitch: LocationSwitch, persist: PersistLocation): Promise<void> {
  if (locationSwitch === "off" || locationSwitch === "never_chosen") return;
  try {
    await persist({ location: null });
  } catch {
    // Not cleared: this turn may still be answered from the old place, the next sync clears it.
    console.warn("[location] saved place not cleared");
  }
}

/**
 * Resolve device geo for nearby / where-am-I asks.
 * Show the system permission sheet immediately — do not ask the model for a city,
 * and do not insert an in-app "Turn on" alert in front of the OS prompt.
 * Location switched off is the user's choice, never undone here: nothing is read or
 * sent, and the server's reply asks for the place. Before the server has said
 * (`unknown`), a fix the phone already allows goes with the turn and nothing is
 * saved: the server applies the switch.
 * A recent fix serves, and the waits are bounded: with no fix in time the turn
 * goes without one. The turn waits for the profile to save only when the save
 * turns Location on (`saveFixPlace`). Coordinates alone never replace the
 * profile's place: a name that comes after the turn went saves then, for the
 * account that asked. A place saved in the last fifteen minutes is not read
 * again: the turn goes without a fix and the server reads it.
 */
export async function resolveClientGeoForQuery(
  token: string,
  queryText: string,
  t: Translate,
  persistLocation: PersistLocation,
  locationSwitch: LocationSwitch,
): Promise<ClientGeoResolveResult> {
  if (!queryNeedsClientGeo(queryText) || locationSwitch === "off") {
    return { ok: true, clientGeo: null };
  }
  const account = tokenSubject(token);
  if (await savedPlaceIsFresh(locationSwitch, account)) return { ok: true, clientGeo: null };

  const allowedBefore = locationSwitch !== "unknown" || (await hasLocationPermission());
  const session = getSessionGeneration();
  const result = await requestDeviceGeo({ quick: true });

  if (result.status === "no_fix") {
    return { ok: true, clientGeo: null };
  }

  if (result.status === "granted") {
    const { geo } = result;
    const place = geo.label?.trim() || null;
    const clientGeo: ClientGeo = {
      label: place ?? formatCoordLabel(geo.latitude, geo.longitude),
      latitude: geo.latitude,
      longitude: geo.longitude,
    };
    const patch = locationPatch(locationSwitch, !allowedBefore, place);
    if (!patch && locationSwitch !== "on") return { ok: true, clientGeo };
    try {
      if (patch) await saveFixPlace(patch, persistLocation, account);
    } catch {
      // Still use this turn's fix; Settings may catch up on next refresh.
    }
    void geo.lateLabel
      ?.then((late) => {
        const name = late?.trim();
        if (name && session === getSessionGeneration()) return saveFixPlace({ location: name }, persistLocation, account);
      })
      .catch(() => undefined);
    return { ok: true, clientGeo };
  }

  // Refused before: the phone asks no more, so Settings is offered, and the turn goes
  // without a place as after a fresh no (the server asks where), never handed back unsent.
  if (result.status === "blocked") {
    void offerSettings("location");
    await forgetSavedPlace(locationSwitch, persistLocation);
    return { ok: true, clientGeo: null };
  }

  if (result.status === "expo_go") {
    void alertDialog({
      title: t("chat.location_required_title"),
      message: t("settings.location_expo_go"),
    });
    return { ok: false };
  }

  if (result.status === "error") {
    void alertDialog({ title: t("settings.location_not_found") });
    return { ok: false };
  }

  // "Don't Allow" on the sheet just shown is an answer: the turn goes without a place (the
  // server asks where), never bounced to Settings and never handed back unsent.
  await forgetSavedPlace(locationSwitch, persistLocation);
  return { ok: true, clientGeo: null };
}
