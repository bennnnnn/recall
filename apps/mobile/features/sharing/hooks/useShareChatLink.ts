import { useCallback } from "react";
import { useTranslation } from "react-i18next";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { shareChatLink } from "@/features/sharing/model/shareChatLink";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import type { IconName } from "@/ui/icons/names";

type Params = {
  token: string | null;
  /** The screen's banner: up while the link is made. */
  showBanner: (message: string, icon?: IconName) => void;
  dismissBanner: () => void;
  /** The screen and account that asked are still on screen. */
  current: () => boolean;
};

/**
 * A chat menu's Share (the chat's ⋮ and the drawer row): makes the chat's public link and
 * opens the share sheet with it (`shareChatLink`). A link that could not be made is a toast
 * with Retry.
 */
export function useShareChatLink({ token, showBanner, dismissBanner, current }: Params) {
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();

  return useCallback(
    (chat: { id: string; title: string | null }) => {
      if (!token) return;
      void shareChatLink(token, chat, {
        creating: () => showBanner(t("share.link_creating"), "link"),
        settled: dismissBanner,
        failed: (key, retry) => {
          if (!feedback) return reportRecoverableError(null, t(key));
          const action = retry ? { action: { label: t("common.retry"), onPress: retry } } : undefined;
          feedback.error(t(key), action);
        },
        current,
      });
    },
    [token, showBanner, dismissBanner, current, feedback, t],
  );
}
