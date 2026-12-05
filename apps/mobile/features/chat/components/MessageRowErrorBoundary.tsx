import { useMemo, type ReactNode } from "react";
import { StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

type Props = {
  /** The row's list key: a reused row showing another message starts clean. */
  resetKey: string;
  children: ReactNode;
};

function RowFallback() {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  return <Text style={s.text}>{t("chat.message_render_failed")}</Text>;
}

/**
 * Keeps a render error inside one chat row. The markdown body has its own
 * boundary; everything else in a bubble (images, places, proposal cards,
 * sources, attachments, the image-gen card) did not, so one bad message
 * reached the root boundary and replaced the whole app.
 */
export function MessageRowErrorBoundary({ resetKey, children }: Props) {
  return (
    <ResettableErrorBoundary area="message_row" resetKey={resetKey} fallback={<RowFallback />}>
      {children}
    </ResettableErrorBoundary>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    text: {
      ...Type.compact,
      color: theme.textSecondary,
      marginVertical: Space.xs,
      paddingHorizontal: Space.md,
    },
  });
}
