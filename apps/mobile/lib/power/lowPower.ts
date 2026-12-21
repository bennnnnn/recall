/**
 * Whether the phone saves power: Low Power Mode on iOS, Battery Saver on Android (expo-battery's
 * native module). While it does, the work that only looks good eases off: the live scanner reads
 * at its slow pace, a looping figure plays once, a streaming reply paints a little less often.
 * Nothing stops working.
 *
 * expo-battery's JS loads only once `requireOptionalNativeModule` finds its native module, as
 * `loadExpoAudio` loads expo-audio: a build made before the module was added (a development
 * client, or an update reaching an older binary) has none, and the package throws on import
 * there. With none, on the web, or on an Android too old to say, the phone is taken to have
 * power to spare.
 *
 * The change event is lost while the app is away (Android unregisters its receiver in the
 * background; iOS tells a suspended app nothing), and the mode often changes then (iOS turns
 * Low Power Mode off past 80% charge; Battery Saver turns itself on): each return to the app
 * reads it again.
 */
import { useSyncExternalStore } from "react";

import { onAppStateChange } from "@/lib/foregroundRefresh";
import { createValueStore } from "@/lib/listenerSet";

type Battery = Pick<typeof import("expo-battery"), "isLowPowerModeEnabledAsync" | "addLowPowerModeListener">;

const lowPower = createValueStore(false);
let stops: (() => void)[] = [];
let started = false;
let failureSaid = false;
/** Each read and event in the order it began: an answer older than the newest is dropped. */
let sequence = 0;
let shownSequence = 0;

/** A build with the module that could not be asked: said once in the log, as phoneLocalization does. */
function sayFailure(error: unknown): void {
  if (failureSaid) return;
  failureSaid = true;
  console.warn("[power] the phone's power-saving mode could not be read", error);
}

function loadBattery(): Battery | null {
  try {
    const { requireOptionalNativeModule } =
      // eslint-disable-next-line @typescript-eslint/no-require-imports -- lazy: Node tests and older builds have no native module
      require("expo-modules-core") as typeof import("expo-modules-core");
    if (!requireOptionalNativeModule("ExpoBattery")) return null;
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- sync, only once its native module is in this build
    return require("expo-battery") as Battery;
  } catch (error) {
    sayFailure(error);
    return null;
  }
}

/** The mode as of the step numbered `step`, unless a later read or event already said it. */
function show(step: number, on: boolean): void {
  if (step < shownSequence) return;
  shownSequence = step;
  lowPower.set(on);
}

function read(battery: Battery): void {
  const step = ++sequence;
  battery.isLowPowerModeEnabledAsync().then((on) => show(step, on === true), sayFailure);
}

/** Reads the mode, follows its event, and reads it again on each return to the app. */
function start(): void {
  if (started) return;
  started = true;
  const battery = loadBattery();
  if (!battery) return;
  try {
    const subscription = battery.addLowPowerModeListener((event) => show(++sequence, event?.lowPowerMode === true));
    stops = [
      () => subscription.remove(),
      onAppStateChange((_state, returned) => {
        if (returned) read(battery);
      }),
    ];
    read(battery);
  } catch (error) {
    // The module could not be asked: the phone is taken to have power to spare.
    sayFailure(error);
  }
}

/** Whether the phone saves power now, for code outside React (a callback, a frame's paint). */
export function isLowPower(): boolean {
  start();
  return lowPower.get();
}

export function subscribeLowPower(listener: () => void): () => void {
  start();
  return lowPower.subscribe(listener);
}

/** Whether the phone saves power, kept current while mounted. */
export function useLowPower(): boolean {
  return useSyncExternalStore(subscribeLowPower, isLowPower, () => false);
}

/** Test-only: forget the module and its state, so the next read loads it again. */
export function resetLowPowerForTest(): void {
  for (const stop of stops) stop();
  stops = [];
  started = false;
  failureSaid = false;
  sequence = 0;
  shownSequence = 0;
  lowPower.reset();
}
