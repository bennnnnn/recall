import { useCallback, useMemo, useState } from "react";

import {
  computeChatHeaderMinimumHeight,
  computeChatLayoutMetrics,
} from "@/features/chat/model/composerLogic";

type Options = {
  insetsTop: number;
  insetsBottom: number;
  windowHeight: number;
  fontScale: number;
  keyboardHeight: number;
  composerHeight: number;
  attachmentExtra: number;
  mathBarExtra?: number;
  messagesLength: number;
  streaming: boolean;
  lastMessageId?: string;
  /** The connection line shows under the header: the list starts below it. */
  connectionNotice?: boolean;
};

export function useChatLayoutMetrics(options: Options) {
  const [measuredHeaderHeight, setMeasuredHeaderHeight] = useState<number>();
  const minimumHeaderHeight = computeChatHeaderMinimumHeight(
    options.insetsTop,
    options.fontScale,
  );
  const onHeaderHeightChange = useCallback(
    (height: number) => {
      const next = Math.max(minimumHeaderHeight, Math.ceil(height));
      setMeasuredHeaderHeight((previous) => {
        const current = Math.max(minimumHeaderHeight, previous ?? 0);
        return current === next ? previous : next;
      });
    },
    [minimumHeaderHeight],
  );
  // The banner over the composer, reported by the chat's chrome once it is laid out (0 when none shows).
  const [bannerExtra, setBannerExtra] = useState(0);
  const onBannerExtraChange = useCallback((extra: number) => {
    setBannerExtra(Math.max(0, Math.ceil(extra)));
  }, []);
  const metrics = useMemo(
    () => computeChatLayoutMetrics({ ...options, measuredHeaderHeight, bannerExtra }),
    [
      options.insetsTop,
      options.insetsBottom,
      options.windowHeight,
      options.fontScale,
      options.keyboardHeight,
      options.composerHeight,
      options.attachmentExtra,
      options.mathBarExtra,
      options.messagesLength,
      options.streaming,
      options.lastMessageId,
      options.connectionNotice,
      measuredHeaderHeight,
      bannerExtra,
    ],
  );
  return useMemo(
    () => ({ ...metrics, onHeaderHeightChange, onBannerExtraChange }),
    [metrics, onHeaderHeightChange, onBannerExtraChange],
  );
}
