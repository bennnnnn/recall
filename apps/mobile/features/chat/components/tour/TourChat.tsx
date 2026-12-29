import { useMemo, useRef } from "react";
import { ScrollView, StyleSheet, View, type ScrollViewInstance } from "react-native";

import { ReplyMarkdown } from "@/components/markdown/ReplyMarkdown";
import { MarkdownErrorBoundary } from "@/components/markdown/MarkdownErrorBoundary";
import { COMPOSER_HEIGHT } from "@/features/chat/components/ChatComposer";
import { UserMessageContent } from "@/features/chat/components/UserMessageContent";
import { USER_COLUMN } from "@/features/chat/components/userColumn";
import { composerBottom } from "@/features/chat/components/tour/composerPoints";
import type { Stage } from "@/lib/tourStage";
import type { Message } from "@/lib/api";
import { useReduceMotion } from "@/lib/theme/motion";
import { Space } from "@/lib/theme/space";

const SENT_AT = "2026-12-29T12:00:00Z";

/** What the user sent, a question or a photo, and Raylem's reply as far as it has come. */
export function TourChat({ stage, sent, photoUri, reply, done }: {
  stage: Stage;
  sent: string;
  photoUri?: string;
  reply: string;
  done: boolean;
}) {
  const reduceMotion = useReduceMotion();
  const list = useRef<ScrollViewInstance>(null);
  const message = useMemo<Message>(
    () => ({ id: "tour", role: "user", content: sent, model: null, created_at: SENT_AT, local_image_uri: photoUri }),
    [photoUri, sent],
  );
  return (
    <ScrollView
      ref={list}
      style={styles.list}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={[styles.page, { paddingBottom: composerBottom(stage) + COMPOSER_HEIGHT + Space.md }]}
      // The answer is at the end of its working: the page follows it down as it is written.
      onContentSizeChange={() => list.current?.scrollToEnd({ animated: !reduceMotion })}
      showsVerticalScrollIndicator={false}
    >
      <View style={styles.user}>
        <UserMessageContent message={message} />
      </View>
      {reply ? (
        <MarkdownErrorBoundary resetKey="tour" content={reply}>
          <ReplyMarkdown content={reply} streaming={!done} presented={done} userText={null} sources={NO_SOURCES} />
        </MarkdownErrorBoundary>
      ) : null}
    </ScrollView>
  );
}

const NO_SOURCES: readonly { url: string }[] = [];

const styles = StyleSheet.create({
  list: { flex: 1 },
  page: { paddingTop: Space.lg, paddingHorizontal: Space.md, gap: Space.md },
  user: { alignSelf: "flex-end", alignItems: "flex-end", maxWidth: `${USER_COLUMN * 100}%` },
});
