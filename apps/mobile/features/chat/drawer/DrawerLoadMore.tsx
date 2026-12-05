import { ActivityIndicator, Pressable, StyleSheet, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { type Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { StateView } from "@/ui/feedback/StateView";

type Props = {
  label: string;
  loadingMore: boolean;
  loadingMoreError: boolean;
  onLoadMore?: () => void;
};

/** The archived section's Show more: a spinner while it reads, Retry when the read failed. */
export function DrawerLoadMore({ label, loadingMore, loadingMoreError, onLoadMore }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = makeStyles(theme);

  if (loadingMoreError && !loadingMore) {
    return <StateView variant="error" compact message={t("common.error")} onRetry={onLoadMore} />;
  }

  return (
    <Pressable
      style={s.loadMore}
      onPress={onLoadMore}
      disabled={loadingMore}
      accessibilityRole="button"
      accessibilityLabel={label}
    >
      {loadingMore ? (
        <ActivityIndicator size="small" color={theme.primary} />
      ) : (
        <Text style={s.loadMoreText}>{label}</Text>
      )}
    </Pressable>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    loadMore: { paddingVertical: Space.sm, alignItems: "center" },
    loadMoreText: { ...Type.label, color: theme.primary },
  });
}
