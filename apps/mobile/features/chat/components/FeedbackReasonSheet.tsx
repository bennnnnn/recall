/** After a thumbs down: why, as any of a few reasons and a note in the user's words, then Submit. */
import { useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { FEEDBACK_NOTE_MAX_CHARS, FEEDBACK_REASONS } from "@/features/chat/model/replyFeedback";
import type { FeedbackDetail, FeedbackReason } from "@/lib/api/types";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { Chip } from "@/ui/controls/Chip";
import { TextField } from "@/ui/controls/TextField";
import { Sheet } from "@/ui/overlay/Sheet";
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
 * The reasons sheet: a centred title, the reasons as chips that wrap (each a checkbox, any
 * number picked, a picked one indigo), a note, and Submit, enabled once a reason is picked or
 * the note has words. Opening it again starts empty. The note and Submit stay above the
 * keyboard while the chips scroll (the sheet's `footer`), the note at most five lines tall.
 */
export function FeedbackReasonSheet({ visible, onClose, onSubmit }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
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
  const footer = (
    <View style={s.footer}>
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
      <Button
        title={t("common.submit")}
        onPress={() => onSubmit({ reasons, note: words })}
        disabled={reasons.length === 0 && !words}
        testID="feedback-reason-submit"
      />
    </View>
  );

  return (
    <Sheet
      visible={visible}
      onClose={() => closeAfterDiscard(words !== "", onClose)}
      variant="bottom"
      keyboardAvoiding
      contentContainerStyle={s.sheet}
      footer={footer}
    >
      <Text style={s.title} accessibilityRole="header">
        {t("chat.feedback_reason_title")}
      </Text>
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
    </Sheet>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    sheet: { paddingHorizontal: Space.md },
    title: {
      ...Type.title,
      color: C.text,
      textAlign: "center",
      paddingTop: Space.xs,
      marginBottom: Space.lg,
    },
    chips: { flexDirection: "row", flexWrap: "wrap", gap: Space.xs },
    footer: { gap: Space.sm, marginTop: Space.md },
  });
}
