import { useSyncExternalStore } from "react";
import { AccessibilityInfo } from "react-native";

import { createValueStore } from "@/lib/listenerSet";

/**
 * The last value the OS reported, shared by every reader: `null` until the first answer.
 *
 * One question to the OS and one listener serve every mounted reader (46 call sites: each
 * chat photo, each skeleton block, the streaming caret). Each mount used to ask the OS again
 * and add a listener of its own, a native round trip per row a list drew. While nothing reads
 * the setting nothing listens; the next reader starts from the value last known and asks again,
 * since the setting may have changed meanwhile.
 */
const setting = createValueStore<boolean | null>(null);
let readers = 0;
let stopListening: (() => void) | null = null;

function startListening(): void {
  const update = (enabled: boolean) => setting.set(enabled);
  void AccessibilityInfo.isReduceMotionEnabled().then(update, () => update(false));
  const subscription = AccessibilityInfo.addEventListener("reduceMotionChanged", update);
  stopListening = () => subscription.remove();
}

function subscribeReduceMotion(listener: () => void): () => void {
  const unsubscribe = setting.subscribe(listener);
  readers += 1;
  if (readers === 1) startListening();
  return () => {
    unsubscribe();
    readers -= 1;
    if (readers > 0) return;
    stopListening?.();
    stopListening = null;
  };
}

/**
 * The OS Reduce Motion setting, or `null` until it is known.
 *
 * Use this where acting on a guess is visible: a scene that autoplays on
 * `false` and is then told `true` has already moved, and freezes a few frames
 * in. Wait for a boolean before starting motion the user did not ask for.
 */
export function useReduceMotionSetting(): boolean | null {
  return useSyncExternalStore(subscribeReduceMotion, setting.get);
}

/** Subscribe to the OS Reduce Motion setting; `false` until it is known. */
export function useReduceMotion(): boolean {
  return useReduceMotionSetting() ?? false;
}
