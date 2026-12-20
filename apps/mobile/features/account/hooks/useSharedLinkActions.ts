import type { Dispatch, SetStateAction } from "react";
import { useTranslation } from "react-i18next";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import type { useSettingsAction } from "@/features/account/components/settingsUi";
import type { ShareLink } from "@/features/sharing/types";
import { api } from "@/lib/api";
import { isGone } from "@/lib/api/gone";
import { notifyDestructive } from "@/lib/haptics";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { isShareCancelled } from "@/lib/share/cancelled";
import { shareOneAtATime } from "@/lib/share/file";
import { presentLinkShareSheet } from "@/lib/share/text";
import { shareFailureKey } from "@/lib/share/unavailable";

/**
 * Settings → Shared links' actions: delete one link or all of them (each confirmed first;
 * a link another device deleted counts as deleted), and send a link again through the
 * share sheet.
 */
export function useSharedLinkActions(
  token: string | null,
  action: ReturnType<typeof useSettingsAction>,
  setLinks: Dispatch<SetStateAction<ShareLink[]>>,
) {
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();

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
      if (!isShareCancelled(error)) reportRecoverableError(feedback, t(shareFailureKey(error, "common.share_failed")));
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
          title: t("settings.shared_links_delete_all_title"),
          message: t("settings.shared_links_delete_all_body"),
          cancelLabel: t("common.cancel"),
          confirmLabel: t("common.delete"),
          destructive: true,
        },
      },
    );
  };

  return { remove, removeAll, shareAgain };
}
