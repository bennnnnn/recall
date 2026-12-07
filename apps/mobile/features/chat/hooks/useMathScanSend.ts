import { useCallback, type MutableRefObject } from "react";

import type { PendingAttachment } from "@/features/attachments/model/attachments";
import {
  composerTextAfterSubjectScan,
  isSolveSubject,
  type ScannerSubject,
} from "@/lib/scanner/subjects";

type Options = {
  /** The composer's live text; a scan keeps what the student had typed. */
  inputRef: MutableRefObject<string>;
  setInput: (text: string) => void;
  /** Puts the scan's photo in the composer, freeing the file it replaces. */
  replacePendingAttachment: (next: PendingAttachment | null) => void;
  setMathScannerOpen: (open: boolean) => void;
  handleSend: (overrideText?: string) => Promise<unknown>;
};

/**
 * What the scanner hands the composer. A Math, Physics or Chemistry scan is the cropped
 * photo, sent at once with its tab's caption: the caption names the subject, and the turn
 * reads the problem off the photo and solves it (the API's subject photo readers); a read
 * that finds nothing is an ordinary photo turn. The photo always goes, so the model sees
 * any diagram.
 *
 * An Other scan (a textbook page, an essay, notes, a map) is only attached, as a photo
 * picked from the attach sheet is: no caption and no send, so the student writes what
 * they want to ask, and the turn reads it as any photo.
 */
export function useMathScanSend({
  inputRef,
  setInput,
  replacePendingAttachment,
  setMathScannerOpen,
  handleSend,
}: Options) {
  const handleMathScanCaptured = useCallback((pending: PendingAttachment, subject: ScannerSubject) => {
    replacePendingAttachment(pending);
    setMathScannerOpen(false);
    if (!isSolveSubject(subject)) return;
    const text = composerTextAfterSubjectScan(inputRef.current, subject);
    setInput(text);
    void handleSend(text);
  }, [handleSend, setInput, replacePendingAttachment, setMathScannerOpen, inputRef]);

  return { handleMathScanCaptured };
}
