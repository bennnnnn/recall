import { useEffect, useState } from "react";
import { Platform } from "react-native";

/**
 * Android's modal copies the status bar look from the screen when it opens,
 * so turn the bar light first and open the modal on the next frame.
 */
export function useLightStatusBarFirst(visible: boolean): boolean {
  const waitForBar = Platform.OS === "android";
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!visible || !waitForBar) {
      setReady(false);
      return;
    }
    const frame = requestAnimationFrame(() => setReady(true));
    return () => cancelAnimationFrame(frame);
  }, [visible, waitForBar]);
  return waitForBar ? visible && ready : visible;
}
