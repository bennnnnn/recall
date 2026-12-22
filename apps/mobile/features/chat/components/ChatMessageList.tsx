import { useCallback, memo, ReactElement, ReactNode, RefObject, useMemo, useState } from "react";
import {
  StyleSheet,
  View,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from "react-native";
import { FlashList, FlashListRef, ListRenderItemInfo } from "@shopify/flash-list";
import { useTranslation } from "react-i18next";

import { PictureVisibility } from "@/features/images/model/pictureVisibility";
import { useRichViewport } from "@/features/chat/hooks/useRichViewport";
import { OlderPageButton, PageButton } from "@/features/chat/components/PageButton";
import { RichViewportContext } from "@/lib/richViewport";
import { isLiveRowId } from "@/features/chat/model/liveRow";
import { createValueStore } from "@/lib/listenerSet";
import { HomeContent } from "@/features/home/components/HomeContent";
import type { ChatListScroll } from "@/features/chat/hooks/useChatScroll";
import { useWarmRenderers } from "@/features/chat/hooks/useWarmRenderers";
import { useComposerDraftActivity } from "@/features/chat/context/ComposerDraftContext";
import type { SeenRows } from "@/features/chat/model/historyWindow";
import { useFullScreenOpen } from "@/ui/overlay/fullScreenOpen";
import { SkeletonChatBubbles } from "@/ui/feedback/SkeletonLoader";
import { Message } from "@/lib/api";
import {
  CHAT_RECYCLE_POOL,
  latchStartRenderingFromBottom,
  messageListItemType,
  messageListKey,
} from "@/lib/messageListLayout";
import { useListContentStyle } from "@/features/chat/hooks/useReadingColumn";
import { Space } from "@/lib/theme/space";

type Props = {
  listRef: RefObject<FlashListRef<Message> | null>;
  messages: Message[];
  headerInset: number;
  listBottomPad: number;
  /**
   * What the composer covers now, the keyboard or maths pad up included: a rich block under
   * it is not seen (a scene there holds still). `listBottomPad` when not given.
   */
  seenBottomPad?: number;
  hasMoreOlder: boolean;
  loadingOlder: boolean;
  /** A window around a highlighted message ends before the newest message: its next page. */
  newerPage?: { loading: boolean; load: () => Promise<void> } | null;
  chatLoading: boolean;
  routeChatId?: string;
  emptyHeight: number;
  renderItem: (info: ListRenderItemInfo<Message>) => ReactElement | null;
  onLoadOlder: () => void;
  /**
   * Whether the "Load earlier" row is on screen, measured as rich blocks are
   * (`useRichBlockPlace`): a page held for unsaved rows is read by itself only then.
   */
  onOlderSeen?: (seen: boolean) => void;
  /** The rows on screen as the reader scrolls: the thread's window never drops one. */
  onRowsSeen?: (rows: SeenRows | null) => void;
  onScroll: (event: NativeSyntheticEvent<NativeScrollEvent>) => void;
  /** A momentum's end: its event measures the whole content (`useReaderDrag`). */
  onScrollEnd: (event?: NativeSyntheticEvent<NativeScrollEvent>) => void;
  /** useChatScroll's wiring: it alone pins the list to the bottom. */
  scroll?: ChatListScroll;
  header?: ReactElement | null;
  /** After the last message, inside the scroll content (the keyboard spacer). */
  footer?: ReactElement | null;
  /**
   * Live talk's call is drawn over the thread, under the header: a screen reader skips the
   * messages it covers, as it skips a page under a sheet, and the thread is not drawn, since
   * the header strip is see-through and the call's turns scrolled up behind it (owner,
   * 2026-12-18). It stays mounted, so it is where it was when the call ends.
   */
  covered?: boolean;
  /** What sits under the home's greeting: the screen's `HomeFoot`. */
  homeFoot?: ReactNode;
  /** A reply on an empty thread, visible even while the composer holds a draft. */
  emptyReply?: ReactNode;
  /** The empty thread's reply holds a message (one waiting to send): no home under it. */
  emptyHasMessage?: boolean;
};

/** What the list draws beyond the screen, and how many rows it keeps off it for reuse. */
const LIST_WINDOW = { drawDistance: 280, maxItemsInRecyclePool: CHAT_RECYCLE_POOL } as const;

/** FlashList never scrolls to the bottom on its own: useChatScroll is the one writer. */
const NO_AUTOSCROLL = -1;

type ViewedRow = { item: Message; index: number | null };

/** The oldest and newest of the rows on screen, in whatever order the list names them; none: null. */
function seenRange(rows: ViewedRow[]): SeenRows | null {
  if (rows.length === 0) return null;
  const at = (row: ViewedRow) => row.index ?? 0;
  const ordered = [...rows].sort((a, b) => at(a) - at(b));
  return { oldest: ordered[0].item.id, newest: ordered[ordered.length - 1].item.id };
}

/** What the rows can see of the list: the picture in progress, and where each rich block is. */
function useListVisibility(
  covered: boolean,
  { onScroll, onRowsSeen, scroll, headerInset, listBottomPad, seenBottomPad = listBottomPad }:
    Pick<Props, "onScroll" | "onRowsSeen" | "scroll" | "headerInset" | "listBottomPad" | "seenBottomPad">,
) {
  const [picture] = useState(() => createValueStore(false));
  const [hidden] = useState(() => createValueStore(false));
  const inset = useMemo(() => ({ top: headerInset, bottom: seenBottomPad }), [headerInset, seenBottomPad]);
  const handlers = { onScroll, onContentSizeChange: scroll?.onContentSizeChange, onLayoutCommit: scroll?.onLayoutCommit };
  // A full-screen page over the thread (the scanner, the plans page, a viewer) keeps it drawn
  // and read, but nobody sees it: its figures hold still and a memory warning lets its
  // WebViews go (reviews of #3173).
  const obscured = useFullScreenOpen();
  const rich = useRichViewport(handlers, covered || obscured, inset);
  const { moved } = rich;
  const visibility = useCallback(({ viewableItems }: { viewableItems: ViewedRow[] }) => {
    picture.set(viewableItems.some(({ item }) => isLiveRowId(item.id)));
    onRowsSeen?.(seenRange(viewableItems));
    moved();
  }, [picture, moved, onRowsSeen]);
  return { visible: covered ? hidden : picture, visibility, viewport: rich.viewport, list: rich.list, areaRef: rich.areaRef };
}

function ChatMessageListComponent({
  listRef, messages, headerInset, listBottomPad, seenBottomPad,
  hasMoreOlder, loadingOlder,
  newerPage = null,
  chatLoading,
  routeChatId,
  emptyHeight,
  renderItem,
  onLoadOlder, onOlderSeen, onRowsSeen,
  onScroll,
  onScrollEnd,
  scroll,
  header,
  footer,
  covered = false,
  homeFoot,
  emptyReply, emptyHasMessage = false,
}: Props) {
  const { t } = useTranslation();
  useWarmRenderers(messages);
  const { visible, visibility, viewport, list, areaRef } = useListVisibility(covered || Boolean(scroll?.hidden), { onScroll, onRowsSeen, scroll, headerInset, listBottomPad, seenBottomPad });
  const contentContainerStyle = useListContentStyle(s.listContent, headerInset, listBottomPad);
  // Latched per chat: a value kept from earlier renders, adjusted while rendering.
  const [startLatch, setStartLatch] = useState({ chatKey: "", value: false });
  const chatKey = `${routeChatId ?? "new"}:${messages.length === 0 ? "empty" : "live"}`;
  const latched = latchStartRenderingFromBottom({
    chatKey,
    previousChatKey: startLatch.chatKey,
    previousValue: startLatch.value,
    messageCount: messages.length,
    hasMoreOlder,
  });
  if (latched.chatKey !== startLatch.chatKey || latched.value !== startLatch.value) setStartLatch(latched);
  const startFromBottom = latched.value;
  const maintainVisibleContentPosition = useMemo(
    () => ({
      disabled: false,
      autoscrollToBottomThreshold: NO_AUTOSCROLL,
      startRenderingFromBottom: startFromBottom,
    }),
    [startFromBottom],
  );

  return (
    <View
      ref={areaRef} collapsable={false} style={s.messagesArea}
      onLayout={(event) => scroll?.onListLayout(event.nativeEvent.layout.height)}
      onTouchStart={scroll?.onReaderTouchStart}
      onTouchEnd={scroll?.onReaderTouchEnd}
    >
      <PictureVisibility.Provider value={visible}><RichViewportContext.Provider value={viewport}>
        <FlashList
          onViewableItemsChanged={visibility}
          ref={listRef}
          data={messages}
          // An opened chat is drawn once it sits at its end, never top-then-jump.
          style={scroll?.hidden || covered ? s.listHidden : s.list}
          {...LIST_WINDOW}
          maintainVisibleContentPosition={maintainVisibleContentPosition}
          keyExtractor={messageListKey}
          getItemType={messageListItemType}
          renderItem={renderItem}
          onScroll={list.onScroll}
          onScrollBeginDrag={scroll?.onReaderDragBegin}
          onMomentumScrollBegin={scroll?.onReaderScrollBegin}
          onScrollEndDrag={scroll?.onReaderScrollEndDrag ?? onScrollEnd}
          onMomentumScrollEnd={onScrollEnd}
          onContentSizeChange={list.onContentSizeChange}
          onCommitLayoutEffect={list.onLayoutCommit}
          scrollEventThrottle={16}
          contentContainerStyle={contentContainerStyle}
          keyboardShouldPersistTaps="handled"
          keyboardDismissMode="interactive"
          accessibilityElementsHidden={covered}
          importantForAccessibility={covered ? "no-hide-descendants" : "auto"}
          ListHeaderComponent={
            hasMoreOlder ? (
              <OlderPageButton label={t("chat.load_earlier")} loadingLabel={t("chat.loading_earlier")}
                loading={loadingOlder} onPress={onLoadOlder} onSeen={onOlderSeen} />
            ) : null
          }
          ListFooterComponent={
            newerPage || footer ? (
              <>
                {newerPage ? (
                  <PageButton label={t("chat.load_newer")} loadingLabel={t("chat.loading_newer")}
                    loading={newerPage.loading} onPress={() => void newerPage.load()} />
                ) : null}
                {footer}
              </>
            ) : null
          }
          ListEmptyComponent={
            <EmptyChat height={emptyHeight} loading={chatLoading && Boolean(routeChatId)}
              homeFoot={homeFoot} reply={emptyReply} hasMessage={emptyHasMessage} />
          }
        />
      </RichViewportContext.Provider></PictureVisibility.Provider>

      {header}
    </View>
  );
}

export const ChatMessageList = memo(ChatMessageListComponent);

/** Home chrome follows draft activity; a quota explanation is the thread's own reply. A message
 * waiting to send (`hasMessage`) clears the home, as a sent one does. */
function EmptyChat({ height, loading, homeFoot, reply, hasMessage }: {
  height: number; loading: boolean; homeFoot: ReactNode; reply: ReactNode; hasMessage: boolean;
}) {
  const composerActive = useComposerDraftActivity();
  return (
    <View style={[emptyStyle, { height }]}>
      {loading ? <SkeletonChatBubbles /> : <><HomeContent composerActive={composerActive || hasMessage} footer={homeFoot} />{reply}</>}
    </View>
  );
}

const emptyStyle = { flexGrow: 1, alignItems: "stretch", justifyContent: "flex-start", paddingTop: Space.xxs } as const;

const s = StyleSheet.create({
  messagesArea: { flex: 1 },
  list: { flex: 1 },
  listHidden: { flex: 1, opacity: 0 },
  listContent: { paddingVertical: Space.xs },
});
