/** After a thumbs down: why, picked from a short list, then Submit. */
import { useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { FEEDBACK_REASONS } from "@/features/chat/model/replyFeedback";
import type { FeedbackReason } from "@/lib/api/types";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { ListRow } from "@/ui/list/ListRow";
import { Sheet } from "@/ui/overlay/Sheet";

type Props = {
  visible: boolean;
  /** Closed without a reason: the thumbs down, already saved, stays. */
  onClose: () => void;
  onSubmit: (reason: FeedbackReason) => void;
};

/**
 * The reasons sheet. Opening it again starts with nothing picked, so Submit waits for a
 * pick each time. The rows are radios in one group; Submit is disabled until one is chosen.
 */
export function FeedbackReasonSheet({ visible, onClose, onSubmit }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [picked, setPicked] = useState<FeedbackReason | null>(null);
  // A new opening forgets the last pick (state set while rendering, as React's docs show).
  const [opened, setOpened] = useState(visible);
  if (opened !== visible) {
    setOpened(visible);
    if (visible) setPicked(null);
  }

  return (
    <Sheet visible={visible} onClose={onClose} variant="bottom" contentContainerStyle={s.sheet}>
      <Text style={s.title} accessibilityRole="header">
        {t("chat.feedback_reason_title")}
      </Text>
      <View accessibilityRole="radiogroup" accessibilityLabel={t("chat.feedback_reason_title")}>
        {FEEDBACK_REASONS.map((reason) => (
          <ListRow
            key={reason}
            appearance="plain"
            title={t(`chat.feedback_reason_${reason}`)}
            radioChecked={picked === reason}
            onPress={() => setPicked(reason)}
            testID={`feedback-reason-${reason}`}
          />
        ))}
      </View>
      <Button
        title={t("chat.feedback_reason_submit")}
        onPress={() => {
          if (picked) onSubmit(picked);
        }}
        disabled={!picked}
        style={s.submit}
        testID="feedback-reason-submit"
      />
    </Sheet>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    sheet: { paddingHorizontal: Space.md },
    title: { ...Type.navTitle, color: C.text, paddingVertical: Space.sm },
    submit: { marginTop: Space.sm },
  });
}
