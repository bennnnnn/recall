import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { MemoryHeaderMenu } from "@/features/memory/components/MemoryHeaderMenu";
import { useClearAllMemories } from "@/features/memory/hooks/useClearAllMemories";
import { useMemoryDocuments } from "@/features/memory/hooks/useMemoryDocuments";
import { documentTitle, groupDocuments } from "@/features/memory/model/memoryDocuments";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { SkeletonList } from "@/ui/feedback/SkeletonLoader";
import { StateView } from "@/ui/feedback/StateView";
import { ListGroup } from "@/ui/list/ListGroup";
import { ListRow } from "@/ui/list/ListRow";

// While Recall reads recent chats for the first time, check back for a while.
const SCAN_POLL_MS = 5000;
const SCAN_POLLS = 36;

export default function MemoryScreen() {
  const view = useAccountViewOwner();
  return <MemoryContent key={view.key} isCurrentView={view.isCurrent} />;
}

function MemoryContent({ isCurrentView }: { isCurrentView: () => boolean }) {
  const { token } = useAuth();
  const { t, i18n } = useTranslation();
  const locale = i18n?.language;
  const theme = useTheme();
  const router = useRouter();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { documents, scanning, full, loading, error, load, readAt } = useMemoryDocuments(token);
  const { clearAll } = useClearAllMemories(isCurrentView);
  const [refreshing, setRefreshing] = useState(false);
  const refreshingRef = useRef(false);

  useEffect(() => {
    if (isCurrentView()) void load();
  }, [isCurrentView, load]);
  // The API back after an outage: the pages read again.
  useReconnectRefresh(() => void load(), { onScreen: isCurrentView, readAt });

  useEffect(() => {
    if (!scanning) return;
    let polls = 0;
    const timer = setInterval(() => {
      polls += 1;
      if (polls > SCAN_POLLS || !isCurrentView()) {
        clearInterval(timer);
        return;
      }
      void load();
    }, SCAN_POLL_MS);
    return () => clearInterval(timer);
  }, [scanning, load, isCurrentView]);

  const sections = useMemo(() => groupDocuments(documents, t, locale), [documents, t, locale]);

  const refresh = useCallback(async () => {
    if (!isCurrentView() || refreshingRef.current) return;
    refreshingRef.current = true;
    setRefreshing(true);
    await load();
    refreshingRef.current = false;
    setRefreshing(false);
  }, [isCurrentView, load]);

  if (!token) return null;
  if (loading) return <SkeletonList />;
  if (error) {
    return (
      <View style={s.center}>
        <StateView
          variant="error"
          title={t("common.load_failed")}
          onRetry={() => { if (isCurrentView()) void load(); }}
          retryLabel={t("common.retry")}
        />
      </View>
    );
  }

  return (
    <View style={s.root}>
      <MemoryHeaderMenu
        items={[
          {
            key: "clear-all",
            label: t("settings.memory_clear_all"),
            icon: "trash",
            destructive: true,
            onPress: () => void clearAll().then((done) => done && isCurrentView() && void load()),
          },
        ]}
      />
      <ScrollView
        style={s.scroll}
        contentContainerStyle={s.content}
        keyboardShouldPersistTaps="handled"
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void refresh()}
            tintColor={theme.primary}
          />
        }
        testID="memory-documents"
      >
        <PageNotices scanning={scanning} full={full} s={s} spinner={theme.primary} />
        {sections.length === 0 && !scanning ? (
          <StateView
            variant="empty"
            icon="sparkles"
            title={t("memory.empty_title")}
            message={t("memory.empty_body")}
            onRetry={() => { if (isCurrentView()) router.replace("/"); }}
            retryLabel={t("chat.new_chat")}
          />
        ) : null}
        {/* Each page its own card, the groups kept in order (You, Topics, Areas). */}
        {sections.flatMap((section) => section.documents).map((document) => {
          const title = documentTitle(document, t);
          return (
            <ListGroup key={document.key} style={s.page} testID={`memory-page-${document.key}`}>
              <ListRow
                title={title}
                accessory="chevron"
                onPress={() => router.push({
                  pathname: "/memory/[key]",
                  params: { key: document.key },
                })}
                accessibilityLabel={title}
                testID={`memory-document-${document.key}`}
              />
            </ListGroup>
          );
        })}
      </ScrollView>
    </View>
  );
}

/** A first read of recent chats, and a memory too full to save more (the server's cap). */
function PageNotices({ scanning, full, s, spinner }: {
  scanning: boolean;
  full: boolean;
  s: ReturnType<typeof makeStyles>;
  spinner: string;
}) {
  const { t } = useTranslation();
  return (
    <>
      {scanning ? (
        <View style={s.scanning} accessibilityLiveRegion="polite" testID="memory-scanning">
          <ActivityIndicator size="small" color={spinner} />
          <Text style={s.scanningText}>{t("memory.scanning")}</Text>
        </View>
      ) : null}
      {full ? (
        <View style={s.scanning} accessibilityLiveRegion="polite" testID="memory-full">
          <Text style={s.scanningText}>{t("memory.full")}</Text>
        </View>
      ) : null}
    </>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    center: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: theme.bg,
    },
    root: { flex: 1, backgroundColor: theme.bg },
    scroll: { flex: 1 },
    content: { padding: Space.md, paddingBottom: Space.lg },
    page: { marginBottom: Space.sm },
    scanning: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      padding: Space.sm,
      marginBottom: Space.md,
      borderRadius: Radius.lg,
      backgroundColor: theme.primaryLight,
    },
    scanningText: { ...Type.caption, color: theme.text, flex: 1 },
  });
}
