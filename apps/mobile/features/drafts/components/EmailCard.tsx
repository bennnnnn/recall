import { useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { CopyButton } from "@/components/CopyButton";
import { CardShell } from "@/components/rich/CardShell";
import { fullEmailText } from "@/features/drafts/model/emailCompose";
import type { EmailDraft } from "@/lib/richBlocks";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";

/** A drafted email to read and copy, as the message card is; a change is asked for in chat
 * (owner, 2026-12-28). */
export function EmailCard({ draft }: { draft: EmailDraft }) {
  const theme = useTheme();
  const { t } = useTranslation();
  const s = useMemo(() => makeStyles(theme), [theme]);

  return (
    <CardShell
      label={t("rich.email_draft")}
      icon="mail"
      accent={false}
      headerActions={<CopyButton text={fullEmailText(draft)} accessibilityLabel={t("chat.email_card_copy")} />}
    >
      <View style={s.body}>
        {draft.to ? (
          <Text style={s.meta} selectable>
            <Text style={s.metaKey}>{t("chat.email_card_to")} </Text>
            {draft.to}
          </Text>
        ) : null}
        {draft.subject ? (
          <Text style={s.subject} selectable>
            <Text style={s.subjectKey}>{t("chat.email_card_subject")} </Text>
            {draft.subject}
          </Text>
        ) : null}
        <Text style={s.bodyText} selectable>
          {draft.body}
        </Text>
      </View>
    </CardShell>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    body: { gap: Space.xs },
    meta: { ...Type.secondary, lineHeight: 20, color: t.textSecondary },
    metaKey: { ...Weight.semibold, color: t.textTertiary },
    subject: {
      ...Type.body,
      ...Weight.bold,
      color: t.text,
    },
    // The same quiet key as "To", so both fields read as label + value.
    subjectKey: { ...Type.secondary, ...Weight.semibold, color: t.textTertiary },
    bodyText: {
      ...Type.body,
      color: t.text,
    },
  });
}
