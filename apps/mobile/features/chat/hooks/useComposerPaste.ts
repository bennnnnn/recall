import { useCallback } from "react";
import { useTranslation } from "react-i18next";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { PASTE_MAX_PAGES } from "@/features/attachments/model/pastedText";
import type { PastedDraft } from "@/features/chat/hooks/useMathKeyboardInsert";
import { readComposerChange, readPastedText, type ComposerPaste } from "@/features/chat/model/composerPaste";
import { MESSAGE_MAX_CHARS, messageChars, messageTooLong } from "@/features/chat/model/messageLimit";
import { useLatestRef } from "@/lib/latestRef";
import type { TextSelection } from "@/lib/math/keyboard/symbols";
import type { ActionFeedbackTone } from "@/ui/feedback/ActionBanner";
import type { IconName } from "@/ui/icons/names";

type Options = {
  input: string;
  /**
   * Makes a long paste the composer's attachment; false when it could not, and the paste
   * then stays text. Absent, or while the composer holds an attachment already (a message
   * takes one), a long paste stays text in the field, unless it would make the draft longer
   * than a message may be. One longer than a paste may be is refused either way.
   */
  onPasteAsFile?: (text: string) => boolean;
  /** Where a refusal is said; the app's toast when absent. */
  onNotice?: (message: string, icon?: IconName, tone?: ActionFeedbackTone) => void;
  hasAttachment: boolean;
  /**
   * The field's own handling (useMathKeyboardInsert): `onChangeText` for every edit that is
   * not a long paste, `pasteText` to put text in at the caret (the maths pad's Paste key).
   */
  field: {
    onChangeText: (next: string) => void;
    pasteText: (text: string, made?: PastedDraft) => unknown;
    /** The draft `pasteText` would make of `text` (the selection replaced, the paste
     * normalized), handed back to `pasteText` so it is made once. */
    pastedDraft?: (text: string) => PastedDraft;
    /** The field's selection, as it last reported it: where a paste goes in. */
    selection?: TextSelection;
  };
};

/**
 * Long text in the composer. More than PASTE_ATTACH_MIN_CHARS pasted in one change go in as a
 * "Pasted text" attachment, and more than a paste may hold add nothing and say why
 * (features/chat/model/composerPaste.ts); everything else reaches the field unchanged.
 * `tooLong`: the draft is longer than a message may be (features/chat/model/messageLimit.ts),
 * so the composer says so and Send waits.
 */
export function useComposerPaste({ input, onPasteAsFile, onNotice, hasAttachment, field }: Options) {
  const { onChangeText, pasteText: insertText } = field;
  const selectionRef = useLatestRef(field.selection);
  const pastedDraftRef = useLatestRef(field.pastedDraft);
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const inputRef = useLatestRef(input);
  const pasteAsFileRef = useLatestRef(hasAttachment ? undefined : onPasteAsFile);

  /** True when `paste` was handled here; the field then holds what it should. `after`: the
   * draft the paste makes kept as text (a selection it replaces gone from it), made only
   * when a long paste stays text. */
  const take = useCallback(
    (paste: ComposerPaste, after: () => string): boolean => {
      if (paste.kind === "text") return false;
      const refuse = (message: string) => {
        if (onNotice) onNotice(message, "alert-circle", "error");
        else feedback?.error(message);
        return true;
      };
      if (paste.kind === "too_long") return refuse(t("chat.paste_too_long", { pages: PASTE_MAX_PAGES }));
      if (pasteAsFileRef.current?.(paste.text)) {
        // Left as it was, the field reverts to the draft by itself (a controlled TextInput).
        if (paste.remaining !== inputRef.current) onChangeText(paste.remaining);
        return true;
      }
      // Kept as text (an attachment is held, or the file could not be made): one that would
      // make the draft too long to send adds nothing, rather than fill the field with up to
      // a paste's 200,000 characters that Send would hold back anyway.
      const chars = messageChars(after());
      if (chars <= MESSAGE_MAX_CHARS) return false;
      return refuse(t("chat.message_too_long", { chars, max: MESSAGE_MAX_CHARS }));
    },
    [pasteAsFileRef, feedback, inputRef, onChangeText, onNotice, t],
  );

  /** The field's onChangeText: a long paste is taken out of it. */
  const onFieldChange = useCallback(
    (next: string) => {
      if (!take(readComposerChange(inputRef.current, next, selectionRef.current), () => next)) onChangeText(next);
    },
    [inputRef, onChangeText, selectionRef, take],
  );

  /** The maths pad's Paste key. */
  const onPadPaste = useCallback(
    (text: string) => {
      if (!text) return;
      // The paste is normalized at most once, and only when it goes in as text: a clipboard
      // refused or handed over as a file is never rewritten.
      let made: PastedDraft | undefined;
      const make = () => (made ??= pastedDraftRef.current?.(text));
      if (take(readPastedText(text, inputRef.current), () => make()?.draft ?? inputRef.current + text)) return;
      insertText(text, make());
    },
    [inputRef, insertText, pastedDraftRef, take],
  );

  return { onFieldChange, onPadPaste, tooLong: messageTooLong(input) };
}
