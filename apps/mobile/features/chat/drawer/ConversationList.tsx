import { useCallback, useMemo, useState } from "react";
import { View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { clearChatHighlightGlobal, closeDrawer, getActiveChatIdGlobal } from "@/features/chat/drawer/drawer";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useTheme } from "@/lib/theme/colors";
import { ActionBanner } from "@/ui/feedback/ActionBanner";
import { ChatActionsMenu } from "@/features/chat/components/ChatActionsMenu";
import { ChatRenameSheet } from "@/features/chat/components/ChatRenameSheet";
import { useAuthToken } from "@/contexts/AuthContext";
import { useDrawerOpen } from "@/contexts/DrawerContext";
import { useChatBulkActions } from "@/features/chat/hooks/useChatBulkActions";
import { useChatMenuActions } from "@/features/chat/hooks/useChatMenuActions";
import { useDrawerChatList } from "@/features/chat/drawer/useDrawerChatList";
import { useDrawerChatSelection } from "@/features/chat/drawer/useDrawerChatSelection";
import { useDrawerNavigation } from "@/features/chat/drawer/useDrawerNavigation";
import { useReminderBadgeCount } from "@/features/todos/hooks/useReminderBadgeCount";
import { Chat } from "@/lib/api";
import {
  bottomChromeFadeColors,
  BOTTOM_CHROME_FADE_LOCATIONS,
  drawerHeaderFade,
} from "@/features/chat/components/chromeFade";
import { tap } from "@/lib/haptics";
import { chatsFromSelection } from "@/features/chat/drawer/drawerChatSelection";
import { ChatRowActions } from "@/features/chat/drawer/ConversationRow";
import { DrawerChatFlashList } from "@/features/chat/drawer/DrawerChatFlashList";
import { DrawerListHeader } from "@/features/chat/drawer/DrawerListHeader";
import { DrawerFooter } from "@/features/chat/drawer/DrawerFooter";
import { DrawerHeader } from "@/features/chat/drawer/DrawerHeader";
import { DrawerNavLinks } from "@/features/chat/drawer/DrawerNavLinks";
import { DrawerSelectionBar } from "@/features/chat/drawer/DrawerSelectionBar";
import {
  FADE_EXTRA,
  FOOTER_CHROME,
  makeConversationListStyles,
  TOP_CHROME,
} from "@/features/chat/drawer/conversationListStyles";

/** A row's long-press: its menu opens where the finger was. */
function useRowMenuAt(showRowMenu: (chat: Chat) => void) {
  const [menuPoint, setMenuPoint] = useState<{ x: number; y: number } | null>(null);
  const onShowRowMenu = useCallback(
    (chat: Chat, point: { x: number; y: number }) => {
      tap();
      setMenuPoint(point);
      showRowMenu(chat);
    },
    [showRowMenu],
  );
  return { menuPoint, onShowRowMenu };
}

export function ConversationList() {
  const token = useAuthToken();
  const isOpen = useDrawerOpen();
  const theme = useTheme();
  const s = useMemo(() => makeConversationListStyles(theme), [theme]);
  const router = useRouter();
  const insets = useSafeAreaInsets();

  const {
    loading, error, refreshing, groups, allChats, load, handleRefresh, noteListView,
    patchChatInGroups,
    insertChatInGroups,
    removeChatFromGroupsById,
    hasOlderChats, loadOlderChats, olderPaging,
    hasMoreArchived, loadMoreArchivedChats, archivedPaging,
    patchChatsInGroups, insertChatsInGroups, removeChatsFromGroupsById,
  } = useDrawerChatList({ isDrawerOpen: isOpen });

  const {
    menuChat, renameVisible, renameText, setRenameText,
    actionBanner, dismissActionBanner, showActionBanner, closeMenu, showRowMenu,
    openShareChat, exportChatPdf,
    openRenameFromMenu, confirmRename, togglePinChat, toggleArchiveChat, confirmDeleteChat,
    closeRename, rowAction,
  } = useChatMenuActions({
    token,
    isDrawerOpen: isOpen,
    patchChatInGroups,
    insertChatInGroups,
    removeChatFromGroupsById,
  });

  const { bulkArchiveChats, bulkDeleteChats } = useChatBulkActions({
    token,
    isDrawerOpen: isOpen,
    patchChatsInGroups,
    insertChatsInGroups,
    removeChatsFromGroupsById,
    reloadChats: () => void load(false, true),
    showActionBanner,
  });

  const listedChats = useMemo(() => isOpen ? [...allChats, ...groups.archived] : [], [isOpen, allChats, groups.archived]);

  const {
    selectionMode,
    selectedIds,
    selectedCount,
    enterSelectionMode,
    exitSelectionMode,
    toggleSelected,
    selectAllListed,
  } = useDrawerChatSelection({
    token,
    isDrawerOpen: isOpen,
    listedChats,
    // "Select all" picks the pinned and dated chats, never archived ones.
    selectableChats: allChats,
  });

  const { unseenCount, showIndicator } = useReminderBadgeCount({
    enabled: Boolean(token),
  });

  const openChat = useCallback(
    (id: string) => {
      clearChatHighlightGlobal();
      closeDrawer();
      router.setParams({ chatId: id, highlightMessage: undefined });
    },
    [router],
  );

  const { newChat, openSettings, openPlans, openReminders, openGallery } = useDrawerNavigation(token);

  const { menuPoint, onShowRowMenu } = useRowMenuAt(showRowMenu);

  const selectedChats = useMemo(
    () => chatsFromSelection(groups, selectedIds),
    [groups, selectedIds],
  );

  const handleBulkArchive = useCallback(() => {
    tap();
    bulkArchiveChats(selectedChats, exitSelectionMode);
  }, [bulkArchiveChats, selectedChats, exitSelectionMode]);

  const handleBulkDelete = useCallback(() => {
    tap();
    bulkDeleteChats(selectedChats, exitSelectionMode);
  }, [bulkDeleteChats, selectedChats, exitSelectionMode]);

  const handleSelectFromMenu = useCallback(() => {
    const chatId = menuChat?.id;
    closeMenu();
    if (chatId) enterSelectionMode(chatId);
  }, [menuChat?.id, closeMenu, enterSelectionMode]);

  // Only the top bar (Recall, new chat) and the bottom bar (account, Settings) are fixed;
  // To-do scrolls with the titles.
  const topInset = insets.top + 8 + TOP_CHROME;
  const bottomInset = insets.bottom + 8 + FOOTER_CHROME;
  const topFadeHeight = topInset + FADE_EXTRA;
  const bottomFadeHeight = bottomInset + FADE_EXTRA;

  // Snapshot when the drawer opens — isOpen flip re-renders this list.
  const activeChatId = isOpen ? getActiveChatIdGlobal() : null;

  const onRetryLoad = useCallback(() => {
    void load(false, true);
  }, [load]);

  const listHeader = useMemo(
    () => (
      <>
        <DrawerNavLinks
          styles={s}
          showIndicator={showIndicator}
          unseenCount={unseenCount}
          onReminders={openReminders}
          onGallery={openGallery}
        />
        <DrawerListHeader
          loading={loading}
          error={error}
          activeChatCount={allChats.length}
          onRetry={onRetryLoad}
        />
      </>
    ),
    [
      s,
      showIndicator,
      unseenCount,
      openReminders,
      openGallery,
      loading,
      error,
      allChats.length,
      onRetryLoad,
    ],
  );

  const topFade = drawerHeaderFade(theme, insets.top + 8, topInset, topFadeHeight);
  const bottomFadeColors = bottomChromeFadeColors(theme);

  return (
    <View style={s.root}>
      {isOpen && <ChatActionsMenu
        visible={menuChat != null}
        anchorPoint={menuPoint}
        title={menuChat?.title ?? null}
        pinned={menuChat?.pinned ?? false}
        archived={menuChat?.archived ?? false}
        onClose={closeMenu}
        onShare={openShareChat}
        onExportPdf={exportChatPdf}
        onRename={openRenameFromMenu}
        onTogglePin={() => void togglePinChat()}
        onToggleArchive={() => void toggleArchiveChat()}
        onDelete={confirmDeleteChat}
        onSelectChats={handleSelectFromMenu}
      />}
      {isOpen && <ChatRenameSheet
        visible={renameVisible}
        value={renameText}
        onChangeText={setRenameText}
        onClose={closeRename}
        onSave={() => void confirmRename()}
      />}
      <ChatRowActions.Provider value={rowAction}>
        <DrawerChatFlashList
          groups={groups}
          activeChatCount={allChats.length}
          loading={loading}
          error={error}
          activeChatId={activeChatId}
          onOpenChat={openChat}
          onShowRowMenu={onShowRowMenu}
          selectionMode={selectionMode}
          selectedIds={selectedIds}
          onToggleSelect={toggleSelected}
          listHeader={listHeader}
          contentPaddingTop={topInset}
          contentPaddingBottom={bottomInset}
          refreshing={refreshing}
          onRefresh={handleRefresh}
          onLoadOlderChats={hasOlderChats ? loadOlderChats : undefined}
          olderPaging={olderPaging}
          onListView={noteListView}
          onLoadMoreArchived={hasMoreArchived ? loadMoreArchivedChats : undefined}
          archivedPaging={archivedPaging}
        />
      </ChatRowActions.Provider>

      <LinearGradient
        colors={topFade.colors}
        locations={topFade.locations}
        style={[s.topFade, { height: topFadeHeight }]}
        pointerEvents="none"
      />

      <LinearGradient
        colors={bottomFadeColors as [string, string, ...string[]]}
        locations={[...BOTTOM_CHROME_FADE_LOCATIONS]}
        style={[s.bottomFade, { height: bottomFadeHeight }]}
        pointerEvents="none"
      />

      <DrawerHeader
        styles={s}
        theme={theme}
        paddingTop={insets.top + 8}
        onNewChat={newChat}
        selectionMode={selectionMode}
        selectedCount={selectedCount}
        onExitSelection={exitSelectionMode}
        onSelectAll={selectAllListed}
      />

      {selectionMode ? (
        <DrawerSelectionBar
          styles={s}
          theme={theme}
          paddingBottom={insets.bottom + 8}
          selectedCount={selectedCount}
          archivableCount={selectedChats.filter((chat) => !chat.archived).length}
          onArchive={handleBulkArchive}
          onDelete={handleBulkDelete}
        />
      ) : (
        <DrawerFooter
          styles={s}
          paddingBottom={insets.bottom + 8}
          onPlans={openPlans}
          onSettings={openSettings}
        />
      )}

      <ActionBanner
        message={actionBanner?.message ?? null}
        icon={actionBanner?.icon}
        bottomOffset={FOOTER_CHROME + 16}
        onDismiss={dismissActionBanner}
      />
    </View>
  );
}
