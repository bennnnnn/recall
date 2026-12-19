import { useCallback, useEffect, useMemo, useState } from "react";
import { ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { useLocalSearchParams } from "expo-router";
import { useTranslation } from "react-i18next";

import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import { MarkdownErrorBoundary } from "@/components/markdown/MarkdownErrorBoundary";
import { ReplyMarkdown } from "@/components/markdown/ReplyMarkdown";
import { useAuth } from "@/contexts/AuthContext";
import { routeShareId, sharedMessageMarkdown } from "@/features/sharing/model/sharedMessage";
import type { SharedChat, SharedMessage } from "@/features/sharing/types";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import { api } from "@/lib/api";
import { isGone } from "@/lib/api/gone";
import { Radius } from "@/lib/theme/radius";
import { readingColumnInset, Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { SkeletonList } from "@/ui/feedback/SkeletonLoader";
import { StateView } from "@/ui/feedback/StateView";

type Load =
  | { state: "loading" }
  | { state: "ready"; chat: SharedChat }
  | { state: "gone" }
  | { state: "failed" };

/**
 * A shared link opened in the app (`/s/{id}`, a universal or app link): the chat's copy as it
 * was when it was shared, drawn as the chat draws it, read-only. The header's Back leaves it.
 * A deleted link, or any text that is no link's id, says the link is not available.
 */
/** A crash here shows the shared error view on this screen, not the whole app's. */
export { ScreenErrorBoundary as ErrorBoundary } from "@/components/ScreenErrorBoundary";

export default function SharedChatScreen() {
  const view = useAccountViewOwner();
  return <SharedChatContent key={view.key} isCurrentView={view.isCurrent} />;
}

function SharedChatContent({ isCurrentView }: { isCurrentView: () => boolean }) {
  const { token } = useAuth();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const shareId = routeShareId(id);
  const { t } = useTranslation();
  // A tablet reads the copy in the chat's column, as the figures inside it already measure
  // (review of #3014).
  const inset = readingColumnInset(useWindowDimensions().width);
  const sides = inset ? { paddingHorizontal: Space.md + inset } : null;
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const [load, setLoad] = useState<Load>({ state: "loading" });

  const read = useCallback(async () => {
    // Signed out is no reason to refuse: holding the link is the permission.
    if (!shareId) return setLoad({ state: "gone" });
    setLoad({ state: "loading" });
    try {
      const chat = await api.getSharedChat(token, shareId);
      if (isCurrentView()) setLoad({ state: "ready", chat });
    } catch (error) {
      if (isCurrentView()) setLoad({ state: isGone(error) ? "gone" : "failed" });
    }
  }, [token, shareId, isCurrentView]);

  useEffect(() => {
    void read();
  }, [read]);

  if (load.state === "loading") return <SkeletonList count={4} />;
  if (load.state === "gone") {
    return (
      <StateView
        variant="empty"
        icon="link"
        title={t("shared_chat.gone_title")}
        message={t("shared_chat.gone_body")}
      />
    );
  }
  if (load.state === "failed") {
    return <StateView variant="error" title={t("common.load_failed")} onRetry={() => void read()} />;
  }

  const { chat } = load;
  return (
    <ScrollView
      style={s.root}
      contentContainerStyle={[s.content, sides]}
      keyboardShouldPersistTaps="handled"
      testID="shared-chat"
    >
      <Text style={s.title} accessibilityRole="header">
        {chat.title?.trim() || t("shared_chat.title")}
      </Text>
      <Text style={s.note}>{t("shared_chat.note")}</Text>
      {chat.messages.map((message, index) => (
        <SharedMessageRow key={index} message={message} s={s} />
      ))}
    </ScrollView>
  );
}

function SharedMessageRow({ message, s }: { message: SharedMessage; s: Styles }) {
  const { t } = useTranslation();
  const content = sharedMessageMarkdown(message.content, {
    photo: t("share.attachment_photo"),
    file: t("share.attachment_file"),
  });
  if (message.role === "user") {
    return (
      <View style={s.userRow} accessibilityLabel={t("share.role_user")}>
        <View style={s.bubble}>
          <MarkdownErrorBoundary resetKey={content} content={content}>
            <MarkdownContent content={content} compact />
          </MarkdownErrorBoundary>
        </View>
      </View>
    );
  }
  return (
    <View style={s.reply}>
      {/* As in the chat (MessageBubble): a message that cannot be drawn reads as plain text,
          and the rest of the shared chat stays. */}
      <MarkdownErrorBoundary resetKey={content} content={content}>
        <ReplyMarkdown content={content} streaming={false} presented userText={null} sources={[]} />
      </MarkdownErrorBoundary>
    </View>
  );
}

type Styles = ReturnType<typeof makeStyles>;

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    root: { flex: 1, backgroundColor: theme.bg },
    content: { padding: Space.md, paddingBottom: Space.xl * 2 },
    title: { ...Type.title, ...Weight.bold, color: theme.text },
    note: { ...Type.caption, color: theme.textSecondary, marginTop: Space.xxs, marginBottom: Space.lg },
    userRow: { flexDirection: "row", justifyContent: "flex-end", marginBottom: Space.md },
    bubble: {
      maxWidth: "85%",
      backgroundColor: theme.userBubble,
      borderRadius: Radius.xl,
      paddingHorizontal: Space.md,
      paddingVertical: Space.xs,
    },
    reply: { marginBottom: Space.lg },
  });
}
