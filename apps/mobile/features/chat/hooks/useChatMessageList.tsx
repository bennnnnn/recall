import { isLiveRowId } from "@/features/chat/model/liveRow";
import { useCallback, useEffect, useMemo, useState } from "react";
import { View } from "react-native";

import { useAuthOptional } from "@/contexts/AuthContext";
import { ChatMessageRow } from "@/features/chat/components/ChatMessageRow";
import { RelatedPromptLines } from "@/features/suggestions/components/RelatedPromptLines";
import { asksWithCard } from "@/lib/clarify/clarifyCard";
import type { Message } from "@/lib/api";
import {
  findLastAssistantId,
  rowNeighbours,
  streamVisualActiveForRow,
  type RowNeighbours,
} from "@/features/chat/model/messageLogic";
import { IMAGE_GEN_PENDING_ASSISTANT_ID } from "@/features/images/model/imageGenMessages";
import type { RateReply } from "@/features/chat/model/replyFeedback";

/** A user row's neighbours: it answers nothing and is followed by nothing it shows. */
const NO_NEIGHBOURS: RowNeighbours = { prior: null, next: null };

/**
 * Each reply's neighbours, read from the list being drawn. A ref written after commit gave
 * rows drawn in the same update as a new list (another chat, an older page, a card's
 * answer) the previous list's neighbours. Rebuilt only when a user message or the order
 * changes, so renderItem keeps its identity while a reply's own text changes.
 */
function useRowNeighbours(messages: Message[]): ReadonlyMap<string, RowNeighbours> {
  const [previous, setPrevious] = useState(() => rowNeighbours(messages));
  const next = useMemo(() => rowNeighbours(messages, previous), [messages, previous]);
  if (next !== previous) setPrevious(next);
  return next;
}

type Options = {
  messages: Message[];
  /** Regenerate edits the server's latest reply, never a historical window's last row. */
  hasMoreNewer?: boolean;
  streaming: boolean;
  finalizing: boolean;
  selectedModel: string;
  highlightedMessageId: string | null;
  sendingMessageId: string | null;
  setMenuVisible: React.Dispatch<React.SetStateAction<boolean>>;
  regenerateResponse: (model: string) => void | Promise<void>;
  regenerating?: boolean;
  handleFeedback: RateReply;
  onSelectSuggestion?: (prompt: string) => void;
  imageGenerating?: boolean;
  onRetryImageGen?: () => void;
  /** A live talk call is up: the replies' actions and follow-ups would talk or send over it. */
  callUp?: boolean;
};

export function useChatMessageList({
  messages, hasMoreNewer = false,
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
  onRetryImageGen, callUp = false,
}: Options) {
  useEffect(() => {
    if (messages.length === 0) setMenuVisible(false);
  }, [messages.length, setMenuVisible]);

  const neighbours = useRowNeighbours(messages);
  const emojiUse = useAuthOptional()?.user?.emoji_use;

  const lastAssistantId = useMemo(
    () => hasMoreNewer ? null : findLastAssistantId(messages),
    [messages, hasMoreNewer],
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
      onRetryImageGen, actionsHidden: callUp,
    }),
    [emojiUse, selectedModel, regenerateResponse, handleFeedback, onRetryImageGen, callUp],
  );

  // Rows get strings, never the list: a reply's feedback, follow-ups or saved text changes
  // neither `neighbours` nor renderItem, so FlashList does not revisit every visible row.
  const renderItem = useCallback(
    ({ item }: { item: Message; index: number }) => {
      const { prior: priorUserText, next: nextUserText } = neighbours.get(item.id) ?? NO_NEIGHBOURS;
      const imageGenPending = item.id === IMAGE_GEN_PENDING_ASSISTANT_ID;
      const live = isLiveRowId(item.id);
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
        !imageGenerating && !callUp &&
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
      imageGenerating, callUp,
      lastAssistantId,
      highlightedMessageId,
      sendingMessageId,
      regenerating,
      onSelectSuggestion,
      neighbours,
    ],
  );

  return { lastAssistantId, headerTitleLabel, renderItem };
}
