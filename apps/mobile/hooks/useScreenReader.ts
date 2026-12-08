import { useEffect, useState } from "react";
import { AccessibilityInfo } from "react-native";

import { reportFailure } from "@/lib/sentry";

/** The OS screen reader (VoiceOver, TalkBack), or `null` until it is known. */
export function useScreenReader(): boolean | null {
  const [on, setOn] = useState<boolean | null>(null);
  useEffect(() => {
    let mounted = true;
    const update = (enabled: boolean) => {
      if (mounted) setOn(enabled);
    };
    // Unknown stays unknown: a screen reader may be on, so the slides do not move.
    void AccessibilityInfo.isScreenReaderEnabled().then(update, (error: unknown) => {
      reportFailure("screen_reader_setting", error);
    });
    const sub = AccessibilityInfo.addEventListener("screenReaderChanged", update);
    return () => {
      mounted = false;
      sub.remove();
    };
  }, []);
  return on;
}
