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
import {
  ARCHIVED_CHAT_SECTION,
  PINNED_CHAT_SECTION,
  type ChatListSectionKey,
} from "@/features/chat/model/listSections";
import { dateGroups } from "@/features/chat/drawer/dateHeadings";
import { isChatTitleGenerating } from "@/features/chat/drawer/drawer";
import { drawerListView, type DrawerChatListItem, type DrawerListView } from "@/features/chat/drawer/drawerListItems";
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
  const chatItems = useMemo<DrawerChatListItem[]>(() => {
    const items: DrawerChatListItem[] = [];
    // Archived waits until every dated page is read: the next page joins the dated sections,
    // so the list's end must be theirs, or it would load out of sight above the archived rows.
    const datedPending = Boolean(groups.next_cursor);
    const own = (section: ChatListSectionKey, title: string, chats: Chat[]) =>
      ({ key: section, title, chats: chats.map((chat) => ({ chat, section })) });
    const sections = [
      own(PINNED_CHAT_SECTION, t("drawer.pinned"), groups.pinned),
      ...dateGroups(groups, t, new Date(today)),
      own(ARCHIVED_CHAT_SECTION, t("drawer.archived"), datedPending ? [] : groups.archived),
    ];

    for (const { key, title, chats } of sections) {
      if (chats.length === 0) continue;
      items.push({ type: "sectionHeader", key, title, first: items.length === 0 });
      for (const { chat, section } of chats) items.push({ type: "row", key: chat.id, chat, section });
      if (key === ARCHIVED_CHAT_SECTION && onLoadMoreArchived) {
        items.push({ type: "archivedMore", key: "archived-more" });
      }
    }
    // While a page remains the list has not ended (nor is it empty): its end row reads the next.
    if (groups.next_cursor) items.push({ type: "olderMore", key: "older-more", cursor: groups.next_cursor });
    return items;
  }, [groups, onLoadMoreArchived, t, today]);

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
      if (item.type === "sectionHeader") return <DrawerSectionHeading title={item.title} first={item.first} />;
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
