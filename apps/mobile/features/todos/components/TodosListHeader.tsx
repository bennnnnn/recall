import { useTranslation } from "react-i18next";

import { StateView } from "@/ui/feedback/StateView";

type Props = {
  error: boolean;
  /** To-dos from an earlier read are listed: a failed read is a refresh that failed, not a page
   * that did not load. */
  stale?: boolean;
  onRetry: () => void;
  /** No to-dos at all: "No to-dos yet". */
  showEmpty: boolean;
  /** Every to-do is completed: "Nothing left to do" over the folded Completed heading, which
   * alone read as an empty page. */
  allDone?: boolean;
};

/** Compact list state; the To-do page intentionally has no calendar wall. */
export function TodosListHeader({
  error,
  stale = false,
  onRetry,
  showEmpty,
  allDone = false,
}: Props) {
  const { t } = useTranslation();

  return (
    <>
      {error ? (
        <StateView
          variant="error"
          title={t(stale ? "common.refresh_failed" : "common.load_failed")}
          onRetry={onRetry}
          retryLabel={t("common.retry")}
        />
      ) : showEmpty ? (
        <StateView
          variant="empty"
          icon="check-circle"
          title={t("todos.empty_title")}
        />
      ) : allDone ? (
        <StateView
          variant="empty"
          compact
          icon="check-circle"
          title={t("todos.empty_open")}
        />
      ) : null}
    </>
  );
}
