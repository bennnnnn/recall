import { useCallback, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { invalidateMemoryDocuments } from "@/features/memory/model/memoryDocumentsCache";
import { memoryFailure, memoryFailureKey } from "@/features/memory/model/memoryFailure";
import { setMemoriesCache } from "@/features/memory/model/memoryListCache";
import { useLatestAttempt } from "@/hooks/useLatestAttempt";
import { api } from "@/lib/api";
import { notifyDestructive } from "@/lib/haptics";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { confirmDialog } from "@/ui/overlay/dialogs";

/**
 * "Clear all memories", from any memory page's menu: confirm, delete every
 * saved fact, and empty the memory caches. Resolves true once they are gone.
 */
export function useClearAllMemories(isCurrentView: () => boolean) {
  const { token } = useAuth();
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const [busy, setBusy] = useState(false);
  const beginAttempt = useLatestAttempt();

  const clearAll = useCallback(async (): Promise<boolean> => {
    if (!token || !isCurrentView() || busy) return false;
    const ok = await confirmDialog({
      title: t("settings.memory_clear_all_confirm_title"),
      message: t("settings.memory_clear_all_confirm_body"),
      cancelLabel: t("common.cancel"),
      confirmLabel: t("common.delete"),
      destructive: true,
    });
    if (!ok || !isCurrentView()) return false;
    const isLatest = beginAttempt();
    setBusy(true);
    let failure: unknown;
    try {
      await api.clearMemories(token);
      setMemoriesCache([]);
      invalidateMemoryDocuments();
      notifyDestructive();
      return true;
    } catch (error) {
      failure = error;
    } finally {
      // Always: the page stays mounted across a blur, and a busy left set would block it.
      setBusy(false);
    }
    // Busy, over a limit or Recall down says so, as the page's other actions do; worded once
    // the button is free, as its connection check takes seconds (`noAnswerKey`).
    const failed = await memoryFailureKey(memoryFailure(failure), "memory.clear_failed");
    if (isCurrentView() && isLatest()) reportRecoverableError(feedback, t(failed));
    return false;
  }, [token, isCurrentView, busy, beginAttempt, t, feedback]);

  return { clearAll, busy };
}
