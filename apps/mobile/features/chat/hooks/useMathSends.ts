import { useCallback } from "react";

/** Sends the draft, or `text`; `leaveComposer` keeps the draft and its file for the next message. */
export type ComposerSend = (text?: string, options?: { leaveComposer?: boolean }) => void;

/** The two sends of the composer that close the math keyboard. Offline the send stops, and the
 * keyboard stays. */
export function useMathSends({ mathBarOpen, isOffline, tooLong, toggleMathBar, onSend }: {
  mathBarOpen: boolean;
  isOffline: boolean;
  tooLong: boolean;
  toggleMathBar: () => void;
  onSend: ComposerSend;
}) {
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
    onSend(question, { leaveComposer: true });
  }, [closeKeyboard, onSend]);
  return { sendAndCloseMath, askConversion };
}
