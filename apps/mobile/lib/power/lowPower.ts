/**
 * Whether the phone saves power: Low Power Mode on iOS, Battery Saver on Android (expo-battery's
 * native module). While it does, the work that only looks good eases off: the live scanner reads
 * at its slow pace, a looping figure plays once, a streaming reply paints a little less often.
 * Nothing stops working.
 *
 * Read through `requireOptionalNativeModule`, as `lib/phoneLocalization.ts` reads its module: a
 * build made before the module was added (a development client, or an update reaching an older
 * binary) has none, and the package's own JS throws on import there. With none, on the web, or
 * on an Android too old to say, the phone is taken to have power to spare.
 */
import { useSyncExternalStore } from "react";

import { createValueStore } from "@/lib/listenerSet";

/** The parts of expo-battery's native module read here. */
type BatteryModule = {
  isLowPowerModeEnabledAsync?: () => Promise<boolean>;
  addListener?: (event: string, listener: (event: { lowPowerMode?: boolean }) => void) => { remove: () => void };
};

/** expo-battery's own event name (`addLowPowerModeListener`). */
const POWER_MODE_EVENT = "Expo.powerModeDidChange";

const lowPower = createValueStore(false);
let watch: { remove: () => void } | null = null;
let started = false;
let failureSaid = false;

/** A build with the module that could not be asked: said once in the log, as phoneLocalization does. */
function sayFailure(error: unknown): void {
  if (failureSaid) return;
  failureSaid = true;
  console.warn("[power] the phone's power-saving mode could not be read", error);
}

function loadBattery(): BatteryModule | null {
  try {
    const { requireOptionalNativeModule } =
      // eslint-disable-next-line @typescript-eslint/no-require-imports -- lazy: Node tests and older builds have no native module
      require("expo-modules-core") as typeof import("expo-modules-core");
    return requireOptionalNativeModule<BatteryModule>("ExpoBattery");
  } catch (error) {
    sayFailure(error);
    return null;
  }
}

/** Reads the mode once and follows it from then on: one native listener for the app's life. */
function start(): void {
  if (started) return;
  started = true;
  const battery = loadBattery();
  if (!battery?.isLowPowerModeEnabledAsync || !battery.addListener) return;
  let heard = false;
  try {
    watch = battery.addListener(POWER_MODE_EVENT, (event) => {
      heard = true;
      lowPower.set(event?.lowPowerMode === true);
    });
    // A change heard before the first read answers is newer than that answer.
    battery.isLowPowerModeEnabledAsync().then(
      (on) => {
        if (!heard) lowPower.set(on === true);
      },
      sayFailure,
    );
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
  watch?.remove();
  watch = null;
  started = false;
  failureSaid = false;
  lowPower.reset();
}
