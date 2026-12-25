import { useCallback, useMemo } from "react";
import { RefreshControl } from "react-native";
import { FlashList, type ViewToken } from "@shopify/flash-list";
import { useTranslation } from "react-i18next";

import { StateView } from "@/ui/feedback/StateView";
import {
  ConversationRow,
  makeConversationRowStyles,
} from "@/features/chat/drawer/ConversationRow";
import { DrawerLoadMore, DrawerPageEnd } from "@/features/chat/drawer/DrawerLoadMore";
import { DrawerSectionHeading } from "@/features/chat/drawer/DrawerSectionHeading";
import { makeConversationListStyles } from "@/features/chat/drawer/conversationListStyles";
import { isChatTitleGenerating } from "@/features/chat/drawer/drawer";
import { drawerListItems, drawerListView, type DrawerChatListItem, type DrawerListView } from "@/features/chat/drawer/drawerListItems";
import type { ChatListPaging } from "@/features/chat/model/chatListCache";
import { Chat, ChatList } from "@/lib/api";
import { startOfDay } from "@/lib/datetime/calendarGrid";
import { useLatestRef } from "@/lib/latestRef";
import { useTheme } from "@/lib/theme/colors";

type Props = {
  groups: ChatList;
  activeChatCount: number;
  loading: boolean;
  error: boolean;
  /** Chat currently open on the home screen (drawer active indicator). */
  activeChatId?: string | null;
  onOpenChat: (id: string) => void;
  /** A month's heading was tapped: the calendar opens on this day. */
  onOpenCalendar?: (day: Date) => void;
  onShowRowMenu: (chat: Chat, point: { x: number; y: number }) => void;
  selectionMode?: boolean;
  selectedIds?: ReadonlySet<string>;
  onToggleSelect?: (chatId: string) => void;
  listHeader: React.ReactElement;
  contentPaddingTop: number;
  contentPaddingBottom: number;
  refreshing: boolean;
  onRefresh: () => void;
  /** Read the next page of older chats; omitted when the list holds them all. */
  onLoadOlderChats?: () => void;
  olderPaging?: ChatListPaging;
  /** Read more archived chats; omitted when the archived section holds them all. */
  onLoadMoreArchived?: () => void;
  archivedPaging?: ChatListPaging;
  /** Where the list is scrolled to, as it moves: a re-read never cuts the rows on screen. */
  onListView?: (view: DrawerListView) => void;
};

/** The list's viewability callback, which FlashList reads once: it says where the list is. */
function useListViewReport(onListView: ((view: DrawerListView) => void) | undefined) {
  const listViewRef = useLatestRef(onListView);
  return useCallback(({ viewableItems }: { viewableItems: ViewToken<DrawerChatListItem>[] }) => {
    listViewRef.current?.(drawerListView(viewableItems.map((token) => token.item)));
  }, [listViewRef]);
}

export function DrawerChatFlashList({
  groups,
  activeChatCount,
  loading,
  error,
  activeChatId = null,
  onOpenChat,
  onOpenCalendar,
  onShowRowMenu,
  selectionMode = false,
  selectedIds,
  onToggleSelect,
  listHeader,
  contentPaddingTop,
  contentPaddingBottom,
  refreshing,
  onRefresh,
  onLoadOlderChats,
  olderPaging = "idle",
  onLoadMoreArchived,
  archivedPaging = "idle",
  onListView,
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeConversationListStyles(theme), [theme]);
  const rowStyles = useMemo(() => makeConversationRowStyles(theme), [theme]);

  // The headings turn with the day, even when no chat moves.
  const today = startOfDay(new Date()).getTime();
  const moreArchived = Boolean(onLoadMoreArchived);
  const chatItems = useMemo(
    () => drawerListItems(groups, { t, now: new Date(today), moreArchived }),
    [groups, moreArchived, t, today],
  );

  const renderChatItem = useCallback(
    ({ item }: { item: DrawerChatListItem }) => {
      if (item.type === "olderMore") {
        return <DrawerPageEnd paging={olderPaging} cursor={item.cursor} onLoadMore={onLoadOlderChats} />;
      }
      if (item.type === "archivedMore") {
        return (
          <DrawerLoadMore
            label={t("drawer.archived_show_more")}
            loadingMore={archivedPaging === "loading"}
            loadingMoreError={archivedPaging === "failed"}
            onLoadMore={onLoadMoreArchived}
          />
        );
      }
      if (item.type === "sectionHeader") {
        const { title, first, opensOn } = item;
        const onOpen = selectionMode ? undefined : onOpenCalendar;
        return <DrawerSectionHeading title={title} first={first} opensOn={opensOn} onOpenCalendar={onOpen} />;
      }
      return (
        <ConversationRow
          chat={item.chat}
          rowStyles={rowStyles}
          active={activeChatId != null && item.chat.id === activeChatId}
          titleGenerating={isChatTitleGenerating(item.chat.id)}
          onOpen={onOpenChat}
          onLongPress={onShowRowMenu}
          selectionMode={selectionMode}
          selected={selectedIds?.has(item.chat.id) ?? false}
          onToggleSelect={selectionMode ? onToggleSelect : undefined}
        />
      );
    },
    [
      rowStyles,
      activeChatId,
      onOpenChat,
      onOpenCalendar,
      onShowRowMenu,
      selectionMode,
      selectedIds,
      onToggleSelect,
      olderPaging,
      onLoadOlderChats,
      archivedPaging,
      onLoadMoreArchived,
      t,
    ],
  );

  const listEmpty =
    activeChatCount === 0 && !loading && !error ? (
      <StateView variant="empty" compact message={t("drawer.no_conversations")} />
    ) : null;

  const contentContainerStyle = useMemo(
    () => ({ paddingTop: contentPaddingTop, paddingBottom: contentPaddingBottom }),
    [contentPaddingTop, contentPaddingBottom],
  );

  const refreshControl = useMemo(
    () => (
      <RefreshControl
        refreshing={refreshing}
        onRefresh={onRefresh}
        colors={[theme.primary]}
        tintColor={theme.primary}
      />
    ),
    [refreshing, onRefresh, theme.primary],
  );

  const onViewable = useListViewReport(onListView);
  return (
    <FlashList
      style={s.list}
      data={chatItems}
      renderItem={renderChatItem}
      keyExtractor={(item) => (item.type === "sectionHeader" ? `section-${item.key}` : item.key)}
      getItemType={(item) => item.type}
      showsVerticalScrollIndicator={false}
      contentContainerStyle={contentContainerStyle}
      keyboardShouldPersistTaps="handled"
      ListHeaderComponent={listHeader}
      ListEmptyComponent={listEmpty}
      refreshControl={refreshControl}
      onEndReached={onLoadOlderChats}
      onViewableItemsChanged={onViewable}
      onEndReachedThreshold={0.5}
    />
  );
}
