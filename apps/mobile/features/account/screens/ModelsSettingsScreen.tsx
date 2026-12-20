import { useCallback, useEffect, useState } from "react";
import { useFocusEffect } from "expo-router";
import { useTranslation } from "react-i18next";

import { UpgradeSheet } from "@/features/billing/components/UpgradeSheet";
import {
  SettingsGroup,
  SettingsPage,
  SettingsSwitchRow,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { buildModelPreferences, useModels } from "@/hooks/useModels";
import { MODEL_CATALOG_FALLBACK } from "@/lib/models/catalogFallback";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { useReconnectRefresh } from "@/lib/network/useReconnectRefresh";
import { planNameKey } from "@/lib/plan";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

function sameModelOrder(a: Set<string>, b: Set<string>): boolean {
  const saved = [...b];
  return a.size === b.size && [...a].every((id, index) => id === saved[index]);
}

/** A model row's line under its name: why its switch cannot move, or that it is degraded. */
function modelRowNote(
  t: (key: string) => string,
  row: { proLocked: boolean; isLastModel: boolean; degraded: boolean },
): string | undefined {
  if (row.proLocked) return t(planNameKey("pro"));
  if (row.isLastModel) return t("settings.model_last_on");
  return row.degraded ? t("settings.model_degraded") : undefined;
}

type DraftPrefs = {
  auto: boolean;
  models: Set<string>;
};

/**
 * No catalog of this account's yet (a fresh install, after a sign-out; its read out, failed or
 * empty): the fallback's one model would save in place of the plan's models, so no switch moves.
 */
function awaitingCatalog(models: readonly unknown[]): boolean {
  return models === MODEL_CATALOG_FALLBACK;
}

/**
 * The live catalog is read here, the one screen that shows it (the disk copy paints until then):
 * on focus, and on a return while it shows, for its availability and degraded notes.
 */
function useCatalogRead(refreshIfStale: () => void): void {
  // No catalog yet because the phone was offline: the API answering again reads it.
  useReconnectRefresh(refreshIfStale);
  useFocusEffect(useCallback(() => {
    refreshIfStale();
    return onAppStateChange((_state, returned) => {
      if (returned) refreshIfStale();
    });
  }, [refreshIfStale]));
}

export default function ModelsSettingsScreen() {
  const { user, updateUser } = useAuth();
  const { t } = useTranslation();
  const { models, isPaid, autoEnabled, modelEnabledSet, refreshIfStale } = useModels();
  const [upgradeVisible, setUpgradeVisible] = useState(false);
  const [draft, setDraft] = useState<DraftPrefs | null>(null);
  const feedback = useActionFeedbackOptional();

  const effectiveAuto = draft?.auto ?? autoEnabled;
  const selected = draft?.models ?? modelEnabledSet;
  const available = models.filter((m) => m.available && (isPaid || m.plan_access === "free"));
  const effectiveModels = new Set([...selected].filter((id) => available.some((m) => m.id === id)));
  const first = available.find((m) => m.id === selected.values().next().value);
  // Something must answer: Auto, or at least one model.
  const autoLocked = effectiveAuto && effectiveModels.size === 0;
  const catalogPending = awaitingCatalog(models);

  useCatalogRead(refreshIfStale);

  useEffect(() => {
    if (!draft) return;
    if (draft.auto === autoEnabled && sameModelOrder(draft.models, modelEnabledSet)) {
      setDraft(null);
    }
  }, [autoEnabled, modelEnabledSet, draft]);

  // Each tap shows at once and saves; saves run in order (AuthContext.updateUser), so taps
  // made while one saves are never dropped and the last one is what the account keeps.
  const patchPreferences = (auto: boolean, modelIds: Set<string>) => {
    if (!auto && modelIds.size === 0) return;
    const pending: DraftPrefs = { auto, models: new Set(modelIds) };
    setDraft(pending);
    void updateUser({ enabled_models: buildModelPreferences(auto, pending.models) }).catch(() => {
      // Back to the account's saved switches, unless a later tap has moved them since.
      setDraft((current) => (current === pending ? null : current));
      reportRecoverableError(feedback, t("settings.setting_save_failed"));
    });
  };

  const toggleModel = (modelId: string, enabled: boolean) => {
    if (!user) return;
    const option = models.find((m) => m.id === modelId);
    if (!option?.available) return;
    if (!isPaid && option.plan_access === "pro") {
      if (enabled) setUpgradeVisible(true);
      return;
    }
    // With Auto off, messages go to the first model on: the one just switched on.
    const rest = [...effectiveModels].filter((id) => id !== modelId);
    const next = new Set(enabled ? [modelId, ...rest] : rest);
    if (next.size === 0 && !effectiveAuto) return;
    patchPreferences(effectiveAuto, next);
  };

  return (
    <>
      <SettingsPage>
        <SettingsGroup>
          <SettingsSwitchRow
            title={t("settings.model_auto")}
            // A switch that cannot move says why, not only by looking pale.
            subtitle={t(catalogPending ? "common.loading" : autoLocked ? "settings.model_auto_needs_model" : "settings.model_auto_summary")}
            value={effectiveAuto}
            disabled={autoLocked || catalogPending}
            onValueChange={(enabled) => patchPreferences(enabled, effectiveModels)}
          />
        </SettingsGroup>

        <SettingsGroup label={!effectiveAuto && first && !catalogPending
          ? t("settings.model_default", { name: first.label })
          : t("settings.models_list")}>
          {models.map((option) => {
            const proLocked = !isPaid && option.plan_access === "pro";
            const enabled = effectiveModels.has(option.id) && !proLocked;
            const isLastModel = enabled && effectiveModels.size <= 1 && !effectiveAuto;
            const switchDisabled = isLastModel || !option.available;

            return (
              <SettingsSwitchRow
                key={option.id}
                title={option.label}
                subtitle={modelRowNote(t, { proLocked, isLastModel, degraded: !option.available || option.healthy === false })}
                value={enabled}
                disabled={switchDisabled || catalogPending}
                onValueChange={(value) => toggleModel(option.id, value)}
              />
            );
          })}
        </SettingsGroup>
      </SettingsPage>
      <UpgradeSheet
        visible={upgradeVisible}
        source="model_gate"
        onClose={() => setUpgradeVisible(false)}
      />
    </>
  );
}
