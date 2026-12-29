/** After a thumbs down: why, as any of a few reasons and a note in the user's words, then Submit. */
import { useState } from "react";
import { StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { FEEDBACK_NOTE_MAX_CHARS, FEEDBACK_REASONS } from "@/features/chat/model/replyFeedback";
import type { FeedbackDetail, FeedbackReason } from "@/lib/api/types";
import { Space } from "@/lib/theme/space";
import { Chip } from "@/ui/controls/Chip";
import { TextField } from "@/ui/controls/TextField";
import { FormSheet } from "@/ui/overlay/FormSheet";
import { useCloseAfterDiscard } from "@/ui/overlay/useCloseAfterDiscard";

/** The note's lines before it scrolls inside: Submit under it stays in view (375 pt, keyboard up). */
const NOTE_MAX_LINES = 5;

type Props = {
  visible: boolean;
  /** Closed without a reason: the thumbs down, already saved, stays. A typed note asks first. */
  onClose: () => void;
  onSubmit: (detail: FeedbackDetail) => void;
};

/**
 * The reasons sheet: the reasons as chips that wrap (each a checkbox, any number picked, a
 * picked one indigo), a note, and the title with Submit, enabled once a reason is picked or the
 * note has words. Opening it again starts empty. The note and Submit stay above the keyboard
 * while the chips scroll (`pinned`), the note at most five lines tall.
 */
export function FeedbackReasonSheet({ visible, onClose, onSubmit }: Props) {
  const { t } = useTranslation();
  const closeAfterDiscard = useCloseAfterDiscard();
  const [picked, setPicked] = useState<ReadonlySet<FeedbackReason>>(() => new Set());
  const [note, setNote] = useState("");
  // A new opening forgets the last answer (state set while rendering, as React's docs show).
  const [opened, setOpened] = useState(visible);
  if (opened !== visible) {
    setOpened(visible);
    if (visible) {
      setPicked(new Set());
      setNote("");
    }
  }

  const toggle = (reason: FeedbackReason) =>
    setPicked((prev) => {
      const next = new Set(prev);
      if (!next.delete(reason)) next.add(reason);
      return next;
    });
  const reasons = FEEDBACK_REASONS.filter((reason) => picked.has(reason));
  const words = note.trim();
  return (
    <FormSheet
      visible={visible}
      title={t("chat.feedback_reason_title")}
      onClose={() => closeAfterDiscard(words !== "", onClose)}
      onSave={() => onSubmit({ reasons, note: words })}
      saveLabel={t("common.submit")}
      saveDisabled={reasons.length === 0 && !words}
      pinned={
        <TextField
          value={note}
          onChangeText={setNote}
          multiline
          maxLines={NOTE_MAX_LINES}
          maxLength={FEEDBACK_NOTE_MAX_CHARS}
          placeholder={t("chat.feedback_note_placeholder")}
          accessibilityLabel={t("chat.feedback_note_placeholder")}
          testID="feedback-note"
        />
      }
    >
      <View style={s.chips}>
        {FEEDBACK_REASONS.map((reason) => (
          <Chip
            key={reason}
            accessibilityRole="checkbox"
            label={t(`chat.feedback_reasons.${reason}`)}
            selected={picked.has(reason)}
            onPress={() => toggle(reason)}
            wrap
            testID={`feedback-reason-${reason}`}
          />
        ))}
      </View>
    </FormSheet>
  );
}

const s = StyleSheet.create({
  chips: { flexDirection: "row", flexWrap: "wrap", gap: Space.xs },
});
