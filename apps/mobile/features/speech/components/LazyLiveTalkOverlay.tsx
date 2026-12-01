/**
 * The Live Talk overlay and its animated orb load with the chat screen settled,
 * not with its first frames, and mount the first time Live Talk opens. After
 * that the overlay stays mounted, so it plays its own exit and draws nothing
 * while closed, as it always did.
 */
import { lazy, Suspense, useEffect, useState, type ComponentProps } from "react";

import type { LiveTalkOverlay } from "@/features/speech/components/LiveTalkOverlay";
import { scheduleIdleTask } from "@/lib/scheduleIdle";
import { reportFailure } from "@/lib/sentry";

type Props = ComponentProps<typeof LiveTalkOverlay>;

/** The chat's own first frames and its cold-start work come before the warm-up. */
export const WARM_LIVE_TALK_OVERLAY_AFTER_MS = 2_000;

function loadOverlay() {
  return import("@/features/speech/components/LiveTalkOverlay");
}

const LiveTalkOverlayLazy = lazy(() => loadOverlay().then((m) => ({ default: m.LiveTalkOverlay })));

/**
 * Loads the overlay's code while the chat is idle. A tap then draws the call's
 * screen at once: in a development build the first load is a round trip to
 * Metro, which held the face back on the first call. A failed warm-up is
 * reported and changes nothing: the tap loads it as before.
 */
function useWarmOverlay(): void {
  useEffect(() => {
    let cancelIdle: (() => void) | null = null;
    const timer = setTimeout(() => {
      cancelIdle = scheduleIdleTask(() => {
        void loadOverlay().catch((error: unknown) => reportFailure("live_talk_load", error));
      });
    }, WARM_LIVE_TALK_OVERLAY_AFTER_MS);
    return () => {
      clearTimeout(timer);
      cancelIdle?.();
    };
  }, []);
}

/**
 * The overlay animates in when `visible` turns true. Mounted already open it
 * would pop in, so the loaded overlay mounts closed for one commit and opens
 * then, the first time as on every later open.
 */
function EnteringOverlay(props: Props) {
  const [entered, setEntered] = useState(false);
  useEffect(() => {
    setEntered(true);
  }, []);
  return <LiveTalkOverlayLazy {...props} visible={entered && props.visible} />;
}

export function LazyLiveTalkOverlay(props: Props) {
  const [opened, setOpened] = useState(props.visible);
  useWarmOverlay();
  if (props.visible && !opened) setOpened(true);
  if (!opened) return null;
  return (
    <Suspense fallback={null}>
      <EnteringOverlay {...props} />
    </Suspense>
  );
}
