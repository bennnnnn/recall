import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsPage,
  SettingsSwitchRow,
  useSettingSave,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { StateView } from "@/ui/feedback/StateView";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import type { Memory } from "@/lib/api";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import {
  fetchMemories,
  getCachedMemories,
  memoriesReadAt,
  subscribeMemoriesCache,
} from "@/features/memory/model/memoryListCache";

/**
 * The facts Recall uses, as the memory cap counts them (`memory_active_fact_cap`): a muted
 * fact is listed (the Memory page can turn it back on) but neither used nor counted.
 */
function activeCount(memories: readonly Memory[]): number {
  return memories.filter((memory) => (memory.status ?? "active") === "active").length;
}

export default function MemorySettingsScreen() {
  const view = useAccountViewOwner();
  return <MemorySettingsContent key={view.key} isCurrentView={view.isCurrent} />;
}

function MemorySettingsContent({ isCurrentView }: { isCurrentView: () => boolean }) {
  const { token, user } = useAuth();
  const { t } = useTranslation();
  const router = useRouter();
  const [memCount, setMemCount] = useState(0);
  const [loadError, setLoadError] = useState(false);
  const requestRef = useRef(0);
  const save = useSettingSave();

  const loadMemories = useCallback(async (force = false) => {
    if (!token || !isCurrentView()) return;
    const request = ++requestRef.current;
    setLoadError(false);
    const result = await fetchMemories(token, { force });
    if (!isCurrentView() || request !== requestRef.current) return;
    if (result.error) setLoadError(true);
    else setMemCount(activeCount(getCachedMemories() ?? result.data));
  }, [token, isCurrentView]);

  // An edit on a Memory page drops the list (`invalidateMemoriesCache`): the count is read
  // again rather than shown as none, which hid it until the page was opened again.
  useEffect(() => subscribeMemoriesCache(() => {
    if (!isCurrentView()) return;
    const cached = getCachedMemories();
    if (cached) setMemCount(activeCount(cached));
    else void loadMemories();
  }), [isCurrentView, loadMemories]);

  useEffect(() => {
    void loadMemories();
  }, [loadMemories]);
  // The API back after an outage: the count read again while the page has focus, unless a read
  // landed since the connection was lost.
  useReconnectRefresh(() => void loadMemories(), { onScreen: isCurrentView, readAt: memoriesReadAt });

  // Each tap saves at once and in order (useSettingSave); a tap on a page left behind does nothing.
  const toggle = useCallback((enabled: boolean) => {
    if (isCurrentView()) save({ memory_enabled: enabled });
  }, [isCurrentView, save]);
  const toggleSensitive = useCallback((enabled: boolean) => {
    if (isCurrentView()) save({ memory_include_sensitive: enabled });
  }, [isCurrentView, save]);

  return (
    <SettingsPage>
      <SettingsGroup>
        <SettingsSwitchRow
          icon="box"
          title={t("settings.memory")}
          subtitle={t("settings.memory_desc")}
          value={user?.memory_enabled ?? true}
          onValueChange={toggle}
        />
        <SettingsSwitchRow
          icon="shield"
          title={t("settings.memory_include_sensitive")}
          subtitle={t("settings.memory_include_sensitive_desc")}
          // Off for a new account (since 2026-11-30), as the server's default.
          value={user?.memory_include_sensitive ?? false}
          onValueChange={toggleSensitive}
        />
        <SettingsLinkRow
          icon="book"
          title={t("settings.memory_view")}
          value={
            memCount > 0
              ? t("settings.memory_count", { count: memCount })
              : undefined
          }
          chevron
          onPress={() => {
            // The Memory page reads its own pages (`/memories/documents`), never this list.
            if (isCurrentView()) router.push("/memory");
          }}
        />
      </SettingsGroup>
      {loadError ? <StateView
        variant="error"
        title={t("common.error")}
        onRetry={() => void loadMemories(true)}
        retryLabel={t("common.retry")}
      /> : null}
    </SettingsPage>
  );
}
