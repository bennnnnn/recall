import { useCallback } from "react";

import { useLatestRef } from "@/lib/latestRef";

/** Sends the draft, or `text`; `leaveComposer` keeps the draft and its file for the next message,
 * and one stopped offline goes later only while `stillAsked`. */
export type ComposerSend = (text?: string, options?: { leaveComposer?: boolean; stillAsked?: () => boolean }) => void;

/** The two sends of the composer that close the math keyboard. Offline the send stops, and the
 * keyboard stays. */
export function useMathSends({ mathBarOpen, isOffline, tooLong, toggleMathBar, onSend, converter }: {
  mathBarOpen: boolean;
  isOffline: boolean;
  tooLong: boolean;
  toggleMathBar: () => void;
  onSend: ComposerSend;
  /** A new object at every change of the conversion, undone or not. */
  converter: object;
}) {
  const shown = useLatestRef(converter);
  const closeKeyboard = useCallback(() => {
    if (mathBarOpen && !isOffline) toggleMathBar();
  }, [mathBarOpen, isOffline, toggleMathBar]);
  const sendAndCloseMath = useCallback(() => {
    if (tooLong) return;
    closeKeyboard();
    onSend();
  }, [closeKeyboard, onSend, tooLong]);
  /** The Converter's own question: the draft waiting under it is the next message. */
  const askConversion = useCallback((question: string) => {
    closeKeyboard();
    const asked = shown.current;
    onSend(question, { leaveComposer: true, stillAsked: () => shown.current === asked });
  }, [closeKeyboard, onSend, shown]);
  return { sendAndCloseMath, askConversion };
}
