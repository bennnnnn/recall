import { useRef, useState, useSyncExternalStore } from "react";
import { ActivityIndicator, StyleSheet } from "react-native";
import { FlashList } from "@shopify/flash-list";
import { useTranslation } from "react-i18next";

import { HeaderButton } from "@/ui/controls/HeaderButton";
import { StateView } from "@/ui/feedback/StateView";
import { ListSeparator } from "@/ui/list/ListGroup";
import { ListRow } from "@/ui/list/ListRow";
import { SettingsSkeleton } from "@/features/account/components/SettingsSkeleton";
import {
  useSettingsAction,
  useSettingsContentStyle,
} from "@/features/account/components/settingsUi";
import { SettingsListRefreshFailed } from "@/features/account/components/SettingsListRefreshFailed";
import { useAuth } from "@/contexts/AuthContext";
import { useFocusedList } from "@/features/account/hooks/useFocusedList";
import { api, type Chat } from "@/lib/api";
import { isGone } from "@/lib/api/gone";
import {
  allArchivedListed,
  fetchChatList,
  fetchMoreArchivedChats,
  forgetDeletedChat,
  getCachedChatList,
  getChatListFetchedAt,
  invalidateChatListCache,
  joinedNewestFirst,
  subscribeChatList,
} from "@/features/chat/model/chatListCache";
import { getSessionGeneration } from "@/lib/auth/session";
import { formatDate } from "@/lib/datetime/format";
import { notifyDestructive } from "@/lib/haptics";
import { reportFailure } from "@/lib/sentry";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";

/** The drawer's chat list holds the archived rows too: a fresh one is read from memory,
 * not downloaded again on every visit (code-health audit NET-19). */
async function readArchivedChats(token: string): Promise<Chat[]> {
  const { data, error } = await fetchChatList(token);
  if (error || !data) throw error ?? new Error("chat list unavailable");
  return data.archived ?? [];
}

/** `readArchivedChats`, again when an unarchive drops the list under the read (sign-out ends it):
 * ended there, the list stopped short of the chats left with nothing to say so. */
async function readFromTop(token: string): Promise<Chat[]> {
  const session = getSessionGeneration();
  for (;;) {
    try {
      return await readArchivedChats(token);
    } catch (error) {
      if (!(error instanceof Error && error.name === "SessionChangedError") || session !== getSessionGeneration()) throw error;
    }
  }
}

/**
 * Whether the chat was still there: one another device already deleted (`isGone`) counts as
 * deleted, as the drawer and the header count it, never as a failure that keeps its row.
 */
async function stillThere(request: Promise<unknown>): Promise<boolean> {
  try {
    await request;
    return true;
  } catch (error) {
    if (isGone(error)) return false;
    throw error;
  }
}

type Paging = "idle" | "loading" | "failed";

/** The archived chats past the first page, read as the list's end is reached. */
function useArchivedPages(token: string | null, addItems: (next: (rows: Chat[]) => Chat[]) => void) {
  const [paging, setPaging] = useState<Paging>("idle");
  // The list read again (back online) can hold every chat left: a page that failed is not missing.
  const complete = useSyncExternalStore(subscribeChatList, allArchivedListed);
  if (complete && paging === "failed") setPaging("idle");
  const reading = useRef(false);
  const loadMore = async () => {
    if (!token || reading.current) return;
    reading.current = true;
    setPaging("loading");
    let added = false;
    // As the drawer's list takes a page: an old chat archived since is further down (`joinedNewestFirst`).
    const add = (archived: Chat[]) =>
      addItems((rows) => {
        const shown = new Set(rows.map((row) => row.id));
        const more = archived.filter((chat) => !shown.has(chat.id));
        added ||= more.length > 0;
        return joinedNewestFirst(rows, more);
      });
    try {
      // An unarchive drops the cached list, and with it where the next page starts. The first page
      // read again, here or by the drawer meanwhile, reaches further: with 51 chats, one
      // unarchived, it is the whole list.
      const cached = getCachedChatList();
      add(cached ? (cached.archived ?? []) : await readFromTop(token));
      while (!added) {
        // Added from the list as it is now: an unarchive or a delete can end as the page lands.
        const now = await fetchMoreArchivedChats(token) && getCachedChatList();
        if (now) {
          add(now.archived);
          continue;
        }
        // No page left, or the list dropped while one was read: from the top again, as the
        // drawer read it meanwhile or read here.
        const again = getCachedChatList();
        add(again ? (again.archived ?? []) : await readFromTop(token));
        if (again && !again.archived_next_cursor) break;
      }
      setPaging("idle");
    } catch (error) {
      reportFailure("chat_page", error);
      // Signed out: nothing failed.
      setPaging(error instanceof Error && error.name === "SessionChangedError" ? "idle" : "failed");
    } finally {
      reading.current = false;
    }
  };
  return { paging, loadMore };
}

/** Under the last row: that more are on their way, or Retry. Nothing said the list went on. */
function ArchivedPageEnd({ paging, onRetry }: { paging: Paging; onRetry: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  if (paging === "failed") {
    return <StateView variant="error" compact message={t("common.load_more_failed")} onRetry={onRetry} />;
  }
  return paging === "loading" ? <ActivityIndicator testID="archived-loading-more" style={s.more} color={theme.primary} /> : null;
}

export default function ArchivedChatsScreen() {
  const { token } = useAuth();
  const { t } = useTranslation();
  const theme = useTheme();
  const contentStyle = useSettingsContentStyle();
  const action = useSettingsAction();
  const { items: chats, setItems: setChats, addItems, loading, loadError, load } =
    useFocusedList(token, readArchivedChats, getChatListFetchedAt);

  const drop = (chat: Chat) => setChats((rows) => rows.filter((row) => row.id !== chat.id));

  const { paging, loadMore } = useArchivedPages(token, addItems);

  const unarchive = (chat: Chat) => {
    if (!token) return;
    void action.run(
      `unarchive:${chat.id}`,
      async () => {
        if (await stillThere(api.setArchive(token, chat.id, false))) invalidateChatListCache();
        else void forgetDeletedChat(chat.id);
        drop(chat);
      },
      { errorKey: "chat.unarchive_failed" },
    );
  };

  const remove = (chat: Chat) => {
    if (!token) return;
    void action.run(
      `delete:${chat.id}`,
      async () => {
        await stillThere(api.deleteChat(token, chat.id));
        notifyDestructive();
        void forgetDeletedChat(chat.id);
        drop(chat);
      },
      {
        errorKey: "chat.delete_failed",
        confirm: {
          title: t("chat.delete_confirm_title"),
          message: t("chat.delete_confirm_body"),
          cancelLabel: t("common.cancel"),
          confirmLabel: t("common.delete"),
          destructive: true,
        },
      },
    );
  };

  if (!token) return null;

  if (loading && chats.length === 0 && !loadError) {
    return <SettingsSkeleton accessibilityLabel={t("settings.archived_chats")} />;
  }

  if (loadError && chats.length === 0) {
    return <StateView variant="error" title={t("common.load_failed")} onRetry={() => void load()} />;
  }

  if (!loading && chats.length === 0) {
    return <StateView variant="empty" icon="archive" title={t("settings.archived_chats_empty")} />;
  }

  return (
    <FlashList keyboardShouldPersistTaps="handled"
      data={chats}
      keyExtractor={(chat) => chat.id}
      style={{ flex: 1, backgroundColor: theme.bg }}
      contentContainerStyle={[contentStyle, s.list]}
      onEndReached={() => void loadMore()}
      onEndReachedThreshold={0.5}
      ListHeaderComponent={<SettingsListRefreshFailed failed={loadError} />}
      ListFooterComponent={<ArchivedPageEnd paging={paging} onRetry={() => void loadMore()} />}
      ItemSeparatorComponent={ListSeparator}
      renderItem={({ item: chat, index }) => (
        <ArchivedChatRow
          chat={chat}
          edge={{ first: index === 0, last: index === chats.length - 1 }}
          busy={action.busy}
          onUnarchive={unarchive}
          onDelete={remove}
        />
      )}
    />
  );
}

/**
 * One archived chat: its title and last date, and its two actions as buttons on the row,
 * so nothing reads as a subtitle and Delete is plainly this chat's. The rows draw as one
 * rounded group, like the rest of Settings.
 */
function ArchivedChatRow({
  chat,
  edge,
  busy,
  onUnarchive,
  onDelete,
}: {
  chat: Chat;
  edge: { first: boolean; last: boolean };
  busy: string | null;
  onUnarchive: (chat: Chat) => void;
  onDelete: (chat: Chat) => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const title = chat.title?.trim() || t("common.untitled");
  const updated = new Date(chat.updated_at);
  return (
    <ListRow
      title={title}
      subtitle={Number.isNaN(updated.getTime()) ? undefined : formatDate(updated, "monthDayYear")}
      numberOfLines={1}
      style={[edge.first && s.firstRow, edge.last && s.lastRow]}
      trailing={
        <>
          <HeaderButton
            icon="unarchive"
            variant="plain"
            accessibilityLabel={`${t("chat.unarchive")}, ${title}`}
            busy={busy === `unarchive:${chat.id}`}
            disabled={busy !== null}
            onPress={() => onUnarchive(chat)}
          />
          <HeaderButton
            icon="trash"
            variant="plain"
            color={theme.danger}
            accessibilityLabel={`${t("chat.delete")}, ${title}`}
            busy={busy === `delete:${chat.id}`}
            disabled={busy !== null}
            onPress={() => onDelete(chat)}
          />
        </>
      }
    />
  );
}

const s = StyleSheet.create({
  // The gap a Settings group keeps under the header.
  list: { paddingTop: Space.lg },
  more: { paddingVertical: Space.lg },
  firstRow: { borderTopLeftRadius: Radius.xl, borderTopRightRadius: Radius.xl },
  lastRow: { borderBottomLeftRadius: Radius.xl, borderBottomRightRadius: Radius.xl },
});
