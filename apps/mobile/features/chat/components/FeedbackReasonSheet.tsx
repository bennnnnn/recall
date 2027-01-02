/** After a thumbs down: why, as any of a few reasons and a note in the user's words, then Submit. */
import { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { FEEDBACK_NOTE_MAX_CHARS, FEEDBACK_REASONS } from "@/features/chat/model/replyFeedback";
import type { FeedbackDetail, FeedbackReason } from "@/lib/api/types";
import { Space } from "@/lib/theme/space";
import { selection } from "@/lib/haptics";
import { useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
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

/** The reasons scroll together. The optional note and Submit stay above the keyboard. */
export function FeedbackReasonSheet({ visible, onClose, onSubmit }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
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
      layout="stacked"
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
      <View style={s.list}>
        {FEEDBACK_REASONS.map((reason, index) => {
          const checked = picked.has(reason);
          const label = t(`chat.feedback_reasons.${reason}`);
          return (
            <Pressable
              key={reason}
              accessibilityLabel={label}
              accessibilityRole="checkbox"
              accessibilityState={{ checked }}
              onPress={() => {
                selection();
                toggle(reason);
              }}
              style={({ pressed }) => [s.row, pressed && { backgroundColor: theme.pressed }]}
              testID={`feedback-reason-${reason}`}
            >
              <View
                style={[
                  s.circle,
                  checked
                    ? { backgroundColor: theme.primary, borderColor: theme.primary }
                    : { borderColor: theme.switchOff },
                ]}
              >
                {checked ? <Icon name="check" size={IconSize.xs} color={theme.onPrimary} /> : null}
              </View>
              <View style={[s.label, index > 0 && { borderTopWidth: StyleSheet.hairlineWidth, borderColor: theme.separator }]}>
                <Text style={[Type.body, { color: theme.text }]}>{label}</Text>
              </View>
            </Pressable>
          );
        })}
      </View>
    </FormSheet>
  );
}

const s = StyleSheet.create({
  list: { borderRadius: Radius.xl, overflow: "hidden" },
  row: { flexDirection: "row", alignItems: "center", paddingLeft: Space.md, gap: Space.sm },
  circle: {
    width: IconSize.sm,
    height: IconSize.sm,
    borderRadius: Radius.full,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  label: {
    flex: 1,
    minHeight: Space.minTouch,
    paddingRight: Space.md,
    paddingVertical: Space.xs,
    justifyContent: "center",
  },
});
