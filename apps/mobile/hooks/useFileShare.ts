import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";

import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { reportRecoverableWarning } from "@/lib/reportRecoverableError";
import { shareOneAtATime } from "@/lib/share/file";
import { ShareInProgressError } from "@/lib/share/unavailable";

type ShareTask = (sheetOpens: () => void) => Promise<void>;

/**
 * A Share button's press and its busy state: busy from the tap, through any download, until
 * the share sheet opens (it spun on behind the open sheet), which the task tells by calling
 * `sheetOpens`. A press while any file share runs is not tried (`shareOneAtATime`) and says so
 * in a toast; any other failure is thrown to the caller, which says what went wrong.
 * The spinner stops when the guard lets go, the watchdog included: a share that never ends
 * (iOS presenting no sheet) left the button spinning until the app restarted.
 */
export function useFileShare(): { sharing: boolean; share: (task: ShareTask) => Promise<void> } {
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const [sharing, setSharing] = useState(false);
  const share = useCallback(async (task: ShareTask) => {
    // Only the press that started a share stops its spinner: a second press, refused while
    // the first runs, must leave the first one's spinner on.
    let started = false;
    try {
      await shareOneAtATime(async (sheetOpens) => {
        started = true;
        setSharing(true);
        await task(sheetOpens);
      }, () => setSharing(false));
    } catch (error) {
      if (!(error instanceof ShareInProgressError)) throw error;
      reportRecoverableWarning(feedback, t("common.share_in_progress"));
    } finally {
      if (started) setSharing(false);
    }
  }, [feedback, t]);
  return { sharing, share };
}
