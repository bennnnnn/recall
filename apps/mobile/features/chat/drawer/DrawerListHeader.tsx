import { useTranslation } from "react-i18next";

import { SkeletonList } from "@/ui/feedback/SkeletonLoader";
import { StateView } from "@/ui/feedback/StateView";

type Props = {
  loading: boolean;
  error: boolean;
  activeChatCount: number;
  onRetry: () => void;
};

/** Above the chats: skeleton rows while the first read loads, Retry when it failed. */
export function DrawerListHeader({ loading, error, activeChatCount, onRetry }: Props) {
  const { t } = useTranslation();

  if (activeChatCount > 0) return null;
  if (loading) return <SkeletonList count={4} />;
  if (!error) return null;
  return (
    <StateView
      variant="error"
      compact
      icon="cloud-off"
      message={t("drawer.cant_reach")}
      onRetry={onRetry}
      retryLabel={t("common.retry")}
    />
  );
}
