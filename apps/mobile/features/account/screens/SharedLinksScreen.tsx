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
import { SettingsListRefreshFailed } from "@/features/account/components/SettingsListRefreshFailed";
import { useAuth } from "@/contexts/AuthContext";
import { useFocusedList } from "@/features/account/hooks/useFocusedList";
import { useSharedLinkActions } from "@/features/account/hooks/useSharedLinkActions";
import type { ShareLink } from "@/features/sharing/types";
import { api } from "@/lib/api";
import { isGone } from "@/lib/api/gone";
import { formatDate } from "@/lib/datetime/format";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";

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
  const contentStyle = useSettingsContentStyle();
  const action = useSettingsAction();
  const { items: links, setItems: setLinks, loading, loadError, loadFailure, load } = useFocusedList(token, readShareLinks, undefined, isGone);

  const { remove, removeAll, shareAgain } = useSharedLinkActions(token, action, setLinks);

  if (!token) return null;

  if (loading && links.length === 0 && !loadError) {
    return <SettingsSkeleton accessibilityLabel={t("settings.shared_links")} />;
  }

  // Sharing switched off on the server answers the list 404 (`require_share_links`): said as the
  // chat menu's Share says it, with no Retry, which could never work. The rows shown before go
  // with it (`useFocusedList`'s `ends`): their links no longer open (review of #3197).
  if (loadError && isGone(loadFailure)) {
    return <StateView variant="error" title={t("share.link_unavailable")} />;
  }
  if (loadError && links.length === 0) {
    return <StateView variant="error" title={t("common.load_failed")} onRetry={() => void load()} />;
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
      keyboardShouldPersistTaps="handled"
      data={links}
      keyExtractor={(link) => link.id}
      style={{ flex: 1, backgroundColor: theme.bg }}
      contentContainerStyle={[contentStyle, s.list]}
      ListHeaderComponent={<SettingsListRefreshFailed failed={loadError} />}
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
