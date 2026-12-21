import { useCallback, useContext, useEffect, useRef, useSyncExternalStore } from "react";

import { usePictureAwake } from "@/hooks/usePictureAwake";
import { isLowPower } from "@/lib/power/lowPower";
import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import {
  getStreamingDraft,
  publishStreamingDraft,
  subscribeStreamingDraft,
  type StreamingDraft,
} from "@/features/chat/model/streamingDraftStore";

/** A picture the stream is drawing: Regenerate on a picture, or a send the server draws. */
function drawingPicture(): boolean {
  return getStreamingDraft()?.status === "image_gen";
}

/**
 * How often the streaming bubble paints while the phone saves power (Low Power Mode, Battery
 * Saver): about 20 times a second, not every frame. Each paint lays the reply's markdown out
 * again; the words still arrive, three frames' worth at a time.
 */
export const LOW_POWER_PAINT_MS = 50;

/**
 * Publishes the streaming bubble's draft at most once a frame (every `LOW_POWER_PAINT_MS`
 * while the phone saves power), so a burst of tokens paints once; null clears it at once, and
 * so does unmounting. While the draft says a
 * picture is being drawn (30 s to 2 minutes), the screen stays on by the composer's picture
 * rule (`usePictureAwake`, review H4): only while the chat is in front and the app active,
 * at most 150 s. The chat renders again only when that changes.
 */
export function useStreamingDraftPublisher(): (draft: StreamingDraft | null) => void {
  const frame = useRef<{ cancel: (() => void) | null; draft: StreamingDraft | null }>({ cancel: null, draft: null });
  usePictureAwake(useSyncExternalStore(subscribeStreamingDraft, drawingPicture), useContext(PictureScreenActive));
  const publish = useCallback((draft: StreamingDraft | null) => {
    const next = frame.current;
    next.draft = draft;
    if (draft === null) {
      next.cancel?.();
      next.cancel = null;
      publishStreamingDraft(null);
      return;
    }
    if (next.cancel != null) return;
    const paint = () => {
      next.cancel = null;
      publishStreamingDraft(next.draft);
    };
    if (isLowPower()) {
      const timer = setTimeout(paint, LOW_POWER_PAINT_MS);
      next.cancel = () => clearTimeout(timer);
    } else {
      const id = requestAnimationFrame(paint);
      next.cancel = () => cancelAnimationFrame(id);
    }
  }, []);
  useEffect(() => () => publish(null), [publish]);
  return publish;
}
