import { StyleSheet, View } from "react-native";
import { FlashList } from "@shopify/flash-list";
import { useTranslation } from "react-i18next";

import { HeaderButton } from "@/ui/controls/HeaderButton";
import { StateView } from "@/ui/feedback/StateView";
import { ListSeparator } from "@/ui/list/ListGroup";
import { ListRow } from "@/ui/list/ListRow";
import { SettingsSkeleton } from "@/features/account/components/SettingsSkeleton";
import {
  SettingsGroup,
  SettingsLinkRow,
  useSettingsAction,
  useSettingsContentStyle,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { useFocusedList } from "@/features/account/hooks/useFocusedList";
import type { ShareLink } from "@/features/sharing/types";
import { api } from "@/lib/api";
import { isGone } from "@/lib/api/gone";
import { formatDate } from "@/lib/datetime/format";
import { notifyDestructive } from "@/lib/haptics";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { isShareCancelled } from "@/lib/share/cancelled";
import { shareOneAtATime } from "@/lib/share/file";
import { presentLinkShareSheet } from "@/lib/share/text";
import { shareFailureKey } from "@/lib/share/unavailable";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { Radius } from "@/lib/radius";
import { Space } from "@/lib/space";
import { useTheme } from "@/lib/theme";

const readShareLinks = (token: string) => api.listShareLinks(token);

/**
 * Settings → Data controls → Shared links: each chat the user shared as a link, newest
 * first, its title and the day it was shared. A row's Share sends its link again, its trash
 * deletes it, and the button under the list deletes them all. A deleted link opens nothing
 * for anyone holding it.
 */
export default function SharedLinksScreen() {
  const { token } = useAuth();
  const { t } = useTranslation();
  const theme = useTheme();
  const feedback = useActionFeedbackOptional();
  const contentStyle = useSettingsContentStyle();
  const action = useSettingsAction();
  const { items: links, setItems: setLinks, loading, loadError, load } = useFocusedList(token, readShareLinks);

  const remove = (link: ShareLink) => {
    if (!token) return;
    void action.run(
      `delete:${link.id}`,
      async () => {
        try {
          await api.deleteShareLink(token, link.id);
        } catch (error) {
          // Already gone (another device deleted it): it is deleted.
          if (!isGone(error)) throw error;
        }
        notifyDestructive();
        setLinks((rows) => rows.filter((row) => row.id !== link.id));
      },
      {
        errorKey: "settings.shared_link_delete_failed",
        confirm: {
          title: t("settings.shared_link_delete_title"),
          message: t("settings.shared_link_delete_body"),
          cancelLabel: t("common.cancel"),
          confirmLabel: t("common.delete"),
          destructive: true,
        },
      },
    );
  };

  const shareAgain = (link: ShareLink) => {
    const title = link.title?.trim() || t("share.default_title");
    void shareOneAtATime(() => presentLinkShareSheet({ url: link.url, title })).catch((error: unknown) => {
      if (!isShareCancelled(error)) reportRecoverableError(feedback, t(shareFailureKey(error, "chat.share_failed")));
    });
  };

  const removeAll = () => {
    if (!token) return;
    void action.run(
      "delete-all",
      async () => {
        await api.deleteAllShareLinks(token);
        notifyDestructive();
        setLinks([]);
      },
      {
        errorKey: "settings.shared_link_delete_failed",
        confirm: {
          title: t("settings.shared_links_delete_all"),
          message: t("settings.shared_links_delete_all_body"),
          cancelLabel: t("common.cancel"),
          confirmLabel: t("common.delete"),
          destructive: true,
        },
      },
    );
  };

  if (!token) return null;

  if (loading && links.length === 0 && !loadError) {
    return <SettingsSkeleton accessibilityLabel={t("settings.shared_links")} />;
  }

  if (loadError && links.length === 0) {
    return <StateView variant="error" title={t("common.error")} onRetry={() => void load()} />;
  }

  if (!loading && links.length === 0) {
    return (
      <StateView
        variant="empty"
        icon="link"
        title={t("settings.shared_links_empty")}
        message={t("settings.shared_links_empty_body")}
      />
    );
  }

  return (
    <FlashList
      data={links}
      keyExtractor={(link) => link.id}
      style={{ flex: 1, backgroundColor: theme.bg }}
      contentContainerStyle={[contentStyle, s.list]}
      ItemSeparatorComponent={ListSeparator}
      renderItem={({ item: link, index }) => (
        <SharedLinkRow
          link={link}
          edge={{ first: index === 0, last: index === links.length - 1 }}
          busy={action.busy}
          onShare={shareAgain}
          onDelete={remove}
        />
      )}
      ListFooterComponent={
        <View style={s.footer}>
          <SettingsGroup>
            <SettingsLinkRow
              title={t("settings.shared_links_delete_all")}
              danger
              busy={action.busy === "delete-all"}
              disabled={action.busy !== null}
              onPress={removeAll}
            />
          </SettingsGroup>
        </View>
      }
    />
  );
}

function SharedLinkRow({
  link,
  edge,
  busy,
  onShare,
  onDelete,
}: {
  link: ShareLink;
  edge: { first: boolean; last: boolean };
  busy: string | null;
  onShare: (link: ShareLink) => void;
  onDelete: (link: ShareLink) => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  const title = link.title?.trim() || t("common.untitled");
  const created = new Date(link.created_at);
  return (
    <ListRow
      title={title}
      subtitle={Number.isNaN(created.getTime()) ? undefined : formatDate(created, "monthDayYear")}
      numberOfLines={1}
      style={[edge.first && s.firstRow, edge.last && s.lastRow]}
      trailing={
        <>
          <HeaderButton
            icon="share"
            variant="plain"
            accessibilityLabel={`${t("common.share")}, ${title}`}
            disabled={busy !== null}
            onPress={() => onShare(link)}
          />
          <HeaderButton
          icon="trash"
          variant="plain"
          color={theme.danger}
          accessibilityLabel={`${t("common.delete")}, ${title}`}
          busy={busy === `delete:${link.id}`}
          disabled={busy !== null}
          onPress={() => onDelete(link)}
          />
        </>
      }
    />
  );
}

const s = StyleSheet.create({
  // The gap a Settings group keeps under the header.
  list: { paddingTop: Space.lg },
  footer: { marginTop: Space.xl },
  firstRow: { borderTopLeftRadius: Radius.xl, borderTopRightRadius: Radius.xl },
  lastRow: { borderBottomLeftRadius: Radius.xl, borderBottomRightRadius: Radius.xl },
});
