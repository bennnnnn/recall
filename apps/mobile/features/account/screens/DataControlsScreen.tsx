import { useEffect } from "react";
import { useNavigation, useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { plainHeaderItems, StackBackButton } from "@/ui/controls/StackBackButton";
import { StateView } from "@/ui/feedback/StateView";
import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsPage,
  SettingsSwitchRow,
  useSettingSave,
  useSettingsAction,
} from "@/features/account/components/settingsUi";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useAuth } from "@/contexts/AuthContext";
import { useDataControls } from "@/features/account/hooks/useDataControls";
import { useLocationSwitch } from "@/features/account/hooks/useLocationSwitch";
import { accountDeleteFailureKey } from "@/lib/auth/accountDelete";
import { api } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { forgetAllChats, invalidateChatListCache } from "@/features/chat/model/chatListCache";
import { notifyDestructive } from "@/lib/haptics";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { shareFailureKey } from "@/lib/share/unavailable";
import { confirmDialog } from "@/ui/overlay/dialogs";

export default function DataControlsScreen() {
  const { token } = useAuth();
  const { progress, exportData, cancelExport, deleteAccount } = useDataControls();
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const router = useRouter();
  const navigation = useNavigation();
  const action = useSettingsAction();
  const busy = progress !== "idle";

  useEffect(() => {
    const back = busy ? null : <StackBackButton fallback="/settings" />;
    navigation.setOptions({
      gestureEnabled: !busy,
      headerLeft: () => back,
      unstable_headerLeftItems: () => plainHeaderItems(back),
    });
  }, [busy, navigation]);

  const doExport = async () => {
    if (!token || busy || action.busy !== null) return;
    const ok = await confirmDialog({
      title: t("settings.export_confirm_title"),
      message: t("settings.export_confirm_body"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("settings.export_confirm"),
    });
    if (!ok) return;
    try {
      await exportData();
    } catch (error) {
      const message = error instanceof Error ? error.message : "";
      if (!message.toLowerCase().includes("cancel")) {
        // A few exports an hour, one at a time: say so rather than "failed".
        const busy = error instanceof ApiRequestError && error.code === "export_busy";
        reportRecoverableError(feedback, t(busy ? "settings.export_busy" : shareFailureKey(error, "settings.export_failed")));
      }
    }
  };

  const confirmDeleteAccount = () => {
    if (!token || busy || action.busy !== null) return;
    void confirmDialog({
      title: t("delete.title"),
      message: t("delete.message"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("common.delete"),
      destructive: true,
    }).then(async (ok) => {
      if (!ok) return;
      const outcome = await deleteAccount();
      if (outcome === "deleted") {
        notifyDestructive();
        router.replace("/login");
      } else if (outcome === "failed" || outcome === "unavailable") {
        reportRecoverableError(feedback, t(accountDeleteFailureKey(outcome)));
      }
    });
  };

  const archiveAll = () =>
    void action.run(
      "archive",
      async () => {
        if (!token) return;
        await api.archiveAllChats(token);
        invalidateChatListCache({ rowsRemoved: true });
      },
      {
        confirm: {
          title: t("settings.archive_all_confirm"),
          message: t("settings.archive_all_body"),
          cancelLabel: t("common.cancel"),
          confirmLabel: t("chat.archive"),
        },
      },
    );

  const deleteAll = () =>
    void action.run(
      "delete",
      async () => {
        if (!token) return;
        await api.deleteAllChats(token);
        notifyDestructive();
        void forgetAllChats(); // as the drawer's delete: open chat and threads go, Library stays
      },
      {
        confirm: {
          title: t("settings.delete_all_chats_title"),
          message: t("settings.delete_all_chats_body"),
          cancelLabel: t("common.cancel"),
          confirmLabel: t("settings.delete_all_chats"),
          destructive: true,
        },
      },
    );

  // Deleting signs out mid-way; keep the progress up instead of redirecting.
  if (progress === "deleting") {
    return (
      <StateView
        variant="loading"
        title={t("settings.delete_progress")}
        message={t("settings.delete_progress_body")}
      />
    );
  }

  if (progress === "exporting") {
    return (
      <StateView
        variant="loading"
        title={t("settings.export_progress")}
        message={t("settings.export_progress_body")}
        onRetry={cancelExport}
        retryLabel={t("common.cancel")}
      />
    );
  }

  return (
    <SettingsPage>
      <SearchAndLocationGroup />
      <SettingsGroup label={t("settings.chats_group")}>
        <SettingsLinkRow title={t("settings.archived_chats")} href="/settings/archived-chats" />
        <SettingsLinkRow title={t("settings.shared_links")} href="/settings/shared-links" />
        <SettingsLinkRow
          title={t("settings.archive_all_chats")}
          busy={action.busy === "archive"}
          disabled={action.busy !== null}
          onPress={archiveAll}
        />
        <SettingsLinkRow
          title={t("settings.delete_all_chats")}
          danger
          busy={action.busy === "delete"}
          disabled={action.busy !== null}
          onPress={deleteAll}
        />
      </SettingsGroup>
      <SettingsGroup label={t("settings.your_data")}>
        <SettingsLinkRow title={t("settings.export")} disabled={action.busy !== null} onPress={() => void doExport()} />
      </SettingsGroup>
      <SettingsGroup label={t("settings.account")}>
        <SettingsLinkRow
          title={t("settings.delete")}
          danger disabled={action.busy !== null}
          onPress={confirmDeleteAccount}
        />
      </SettingsGroup>
    </SettingsPage>
  );
}

/** What leaves the phone besides the chat: web searches, photo lookups and the device
 * location. Web and image search are separate switches (owner, 2026-12-06). */
function SearchAndLocationGroup() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const save = useSettingSave();
  const location = useLocationSwitch();
  return (
    <SettingsGroup label={t("settings.search_location")}>
      <SettingsSwitchRow
        icon="search"
        title={t("settings.web_search")}
        subtitle={t("settings.web_search_desc")}
        value={user?.web_search_enabled !== false}
        onValueChange={(next) => save({ web_search_enabled: next })}
      />
      <SettingsSwitchRow
        icon="image"
        title={t("settings.image_search")}
        subtitle={t("settings.image_search_desc")}
        value={user?.image_search_enabled !== false}
        onValueChange={(next) => save({ image_search_enabled: next })}
      />
      <SettingsSwitchRow
        icon="map-pin"
        title={t("settings.use_current_location")}
        subtitle={t("settings.use_current_location_desc")}
        value={location.on}
        onValueChange={location.toggle}
      />
    </SettingsGroup>
  );
}
