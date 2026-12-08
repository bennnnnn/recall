import { useEffect, useState } from "react";
import { AppState } from "react-native";

import { onAppStateChange } from "@/lib/foregroundRefresh";

/** The app is in the foreground: not in the background, nor under an OS alert (inactive). */
export function useAppActive(): boolean {
  const [active, setActive] = useState(AppState.currentState !== "background");
  useEffect(() => onAppStateChange((state) => setActive(state === "active")), []);
  return active;
}
