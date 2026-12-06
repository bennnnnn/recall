import { useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { Image } from "expo-image";
import { useTranslation } from "react-i18next";

import { getInitials } from "@/lib/profile";
import { attachmentRequestHeaders, resolveAttachmentUri } from "@/features/attachments/model/attachmentUri";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Weight } from "@/lib/theme/type";

/**
 * The profile picture when it loads, otherwise the user's initials (also when it fails).
 * `muted` draws the initials on a quiet grey instead of the accent (the drawer, owner 2026-12-05).
 */
export function Avatar({
  name,
  uri,
  token = null,
  size = 34,
  muted = false,
}: {
  name: string | null;
  uri?: string | null;
  token?: string | null;
  size?: number;
  muted?: boolean;
}) {
  const theme = useTheme();
  const { i18n } = useTranslation();
  const styles = useMemo(() => makeStyles(theme), [theme]);
  const dim = { width: size, height: size, borderRadius: size / 2 };
  // A photo that fails (deleted, expired, offline) falls back to the initials, not a blank circle.
  const [failedUri, setFailedUri] = useState<string | null>(null);

  if (uri && uri !== failedUri) {
    const resolvedUri = resolveAttachmentUri({ path: uri }) ?? uri;
    return (
      <Image
        testID="avatar-image"
        source={{ uri: resolvedUri, headers: attachmentRequestHeaders(resolvedUri, token) }}
        style={[dim, { backgroundColor: theme.surface }]}
        contentFit="cover"
        cachePolicy="memory-disk"
        onError={() => setFailedUri(uri)}
      />
    );
  }
  return (
    <View testID="avatar-initials" style={[dim, styles.fallback, muted && styles.fallbackMuted]}>
      {/* The circle is a fixed size, so its initials are too. */}
      <Text style={[styles.text, muted && styles.textMuted, { fontSize: size * 0.4 }]} allowFontScaling={false}>
        {getInitials(name, i18n.language)}
      </Text>
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    fallback: {
      backgroundColor: theme.primary,
      alignItems: "center",
      justifyContent: "center",
    },
    fallbackMuted: { backgroundColor: theme.avatarFill },
    text: { color: theme.onPrimary, ...Weight.bold },
    textMuted: { color: theme.textSecondary },
  });
}
