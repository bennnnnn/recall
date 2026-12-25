import { useEffect } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { type Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import type { ChatListPaging } from "@/features/chat/model/chatListCache";
import { useLatestRef } from "@/lib/latestRef";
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
    return <StateView variant="error" compact message={t("common.load_more_failed")} onRetry={onLoadMore} />;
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

type PageEndProps = {
  paging: ChatListPaging;
  /** The page it reads: each cursor is read once on its own, so a read that lands nothing never loops. */
  cursor: string;
  onLoadMore?: () => void;
};

/**
 * The dated chats' end while pages remain: it reads the next page as it comes into view, even
 * where the list is too short to scroll (every chat on the page archived), a spinner while it
 * reads, Retry when the read failed.
 */
export function DrawerPageEnd({ paging, cursor, onLoadMore }: PageEndProps) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = makeStyles(theme);
  const latest = useLatestRef({ paging, onLoadMore });

  useEffect(() => {
    if (latest.current.paging === "idle") latest.current.onLoadMore?.();
  }, [cursor, latest]);

  if (paging === "failed") {
    return <StateView variant="error" compact message={t("common.load_more_failed")} onRetry={onLoadMore} />;
  }
  return (
    <View style={s.loadMore}>
      <ActivityIndicator size="small" color={theme.primary} />
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    loadMore: { paddingVertical: Space.sm, alignItems: "center" },
    loadMoreText: { ...Type.label, color: theme.primary },
  });
}
