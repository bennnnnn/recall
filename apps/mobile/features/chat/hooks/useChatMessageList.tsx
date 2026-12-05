import { useCallback, useEffect, useMemo } from "react";
import { View } from "react-native";

import { useAuthOptional } from "@/contexts/AuthContext";
import { ChatMessageRow } from "@/features/chat/components/ChatMessageRow";
import { RelatedPromptLines } from "@/features/suggestions/components/RelatedPromptLines";
import { asksWithCard } from "@/lib/clarify/clarifyCard";
import type { Message } from "@/lib/api";
import {
  findLastAssistantId,
  nextUserTextFor,
  priorUserTextFor,
  streamVisualActiveForRow,
} from "@/features/chat/model/messageLogic";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";
import { useLatestRef } from "@/lib/latestRef";

type Options = {
  messages: Message[];
  streaming: boolean;
  finalizing: boolean;
  selectedModel: string;
  highlightedMessageId: string | null;
  sendingMessageId: string | null;
  setMenuVisible: React.Dispatch<React.SetStateAction<boolean>>;
  regenerateResponse: (model: string) => void | Promise<void>;
  regenerating?: boolean;
  handleFeedback: (messageId: string, next: "up" | "down" | null) => void;
  onSelectSuggestion?: (prompt: string) => void;
  imageGenerating?: boolean;
  onRetryImageGen?: () => void;
};

export function useChatMessageList({
  messages,
  streaming,
  finalizing,
  selectedModel,
  highlightedMessageId,
  sendingMessageId,
  setMenuVisible,
  regenerateResponse,
  regenerating = false,
  handleFeedback,
  onSelectSuggestion,
  imageGenerating = false,
  onRetryImageGen,
}: Options) {
  useEffect(() => {
    if (messages.length === 0) setMenuVisible(false);
  }, [messages.length, setMenuVisible]);

  const messagesRef = useLatestRef(messages);
  const emojiUse = useAuthOptional()?.user?.emoji_use;

  const lastAssistantId = useMemo(
    () => findLastAssistantId(messages),
    [messages],
  );

  const headerTitleLabel = null;

  // Only what every row reads alike. The last reply, the message being sent, the highlight
  // and `regenerating` reach each row as its own boolean in renderItem: a turn that moves
  // one of them re-renders the rows whose flag changed, never every visible row.
  const sharedRowProps = useMemo(
    () => ({
      emojiUse,
      selectedModel,
      onRegenerate: regenerateResponse,
      onFeedback: handleFeedback,
      onRetryImageGen,
    }),
    [emojiUse, selectedModel, regenerateResponse, handleFeedback, onRetryImageGen],
  );

  // Read messages from a ref so feedback/refetch/done does not change
  // renderItem identity and force FlashList to revisit every visible row.
  const renderItem = useCallback(
    ({ item, index }: { item: Message; index: number }) => {
      const priorUserText = priorUserTextFor(messagesRef.current, index);
      const nextUserText = nextUserTextFor(messagesRef.current, index);
      const imageGenPending = item.id === IMAGE_GEN_PENDING_ASSISTANT_ID;
      const live = item.id === "streaming" || imageGenPending;
      const streamVisualActive =
        imageGenPending ||
        streamVisualActiveForRow(item.role, item.id, lastAssistantId, streaming, finalizing);
      const isLastAssistant = item.role === "assistant" && item.id === lastAssistantId;
      // The reply streaming in and the reply saved at `done` are one row: the
      // same elements, so the turn ending updates it instead of creating it again.
      const row = (
        <ChatMessageRow
          item={item}
          priorUserText={priorUserText}
          nextUserText={nextUserText}
          streamVisualActive={streamVisualActive}
          live={live}
          imageGenPending={imageGenPending}
          isLastAssistant={isLastAssistant}
          highlighted={item.id === highlightedMessageId}
          isSending={item.id === sendingMessageId}
          regenerating={item.id === lastAssistantId ? regenerating : false}
          {...sharedRowProps}
        />
      );

      // Every row keeps the same root <View> so the follow-up questions appearing
      // after stream end (or lastAssistantId moving to a new reply) never
      // changes the root element type — that would remount the whole bubble.
      const relatedPrompts =
        isLastAssistant && !asksWithCard(item.content)
          ? (item.related_prompts ?? [])
          : [];
      const showRelated =
        !streaming &&
        !finalizing &&
        !imageGenerating &&
        relatedPrompts.length > 0 &&
        Boolean(onSelectSuggestion);
      return (
        <View>
          {row}
          {showRelated && onSelectSuggestion ? (
            <RelatedPromptLines prompts={relatedPrompts} onSelect={onSelectSuggestion} />
          ) : null}
        </View>
      );
    },
    [
      sharedRowProps,
      streaming,
      finalizing,
      imageGenerating,
      lastAssistantId,
      highlightedMessageId,
      sendingMessageId,
      regenerating,
      onSelectSuggestion,
      messagesRef,
    ],
  );

  return { lastAssistantId, headerTitleLabel, renderItem };
}
