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
  // The player and measured banner above the composer, reported by the chat's chrome.
  const [bannerExtra, setBannerExtra] = useState(0);
  const onBannerExtraChange = useCallback((extra: number) => {
    setBannerExtra(Math.max(0, Math.ceil(extra)));
  }, []);
  const metrics = useMemo(
    () => computeChatLayoutMetrics({
      insetsTop: options.insetsTop,
      insetsBottom: options.insetsBottom,
      windowHeight: options.windowHeight,
      fontScale: options.fontScale,
      keyboardHeight: options.keyboardHeight,
      composerHeight: options.composerHeight,
      attachmentExtra: options.attachmentExtra,
      mathBarExtra: options.mathBarExtra,
      messagesLength: options.messagesLength,
      streaming: options.streaming,
      lastMessageId: options.lastMessageId,
      connectionNotice: options.connectionNotice,
      measuredHeaderHeight, bannerExtra,
    }),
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
