import { useTranslation } from "react-i18next";

import { confirmDialog } from "@/ui/overlay/dialogs";

/**
 * Close a sheet that holds typed text: at once when there is nothing to lose, else only once
 * the user says to discard it. A tap on the scrim, Back or a swipe down threw a typed paragraph
 * away without a word (`FieldSheet`, the dislike sheet's note).
 */
export function useCloseAfterDiscard(): (unsaved: boolean, close: () => void) => void {
  const { t } = useTranslation();
  return (unsaved, close) => {
    if (!unsaved) {
      close();
      return;
    }
    void confirmDialog({
      title: t("common.discard_changes_title"),
      confirmLabel: t("common.discard"),
      cancelLabel: t("common.keep_editing"),
      destructive: true,
    }).then((discard) => {
      if (discard) close();
    });
  };
}
