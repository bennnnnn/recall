import { useState } from "react";
import { Linking, Platform } from "react-native";
import { useTranslation } from "react-i18next";

import { UpgradeSheet } from "@/features/billing/components/UpgradeSheet";
import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsValueRow,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { useLibraryStorage } from "@/features/account/hooks/useLibraryStorage";
import { storageUsedOfTotal } from "@/features/account/model/storageSize";
import { planNameKey, planOf } from "@/lib/plan";

/** This platform's subscriptions page: where a subscription is managed when the store names
 * no page of its own. */
function platformSubscriptionsUrl(): string {
  return Platform.OS === "ios"
    ? "https://apps.apple.com/account/subscriptions"
    : "https://play.google.com/store/account/subscriptions";
}

/** Opens RevenueCat's Customer Center. Where it cannot open (Expo Go, no store set up, or it
 * failed), the page of the store that billed the subscription (RevenueCat's `managementURL`: a
 * plan bought on Android is managed in Google Play, even from an iPhone), else this platform's. */
async function openSubscriptionManagement(): Promise<void> {
  const { presentCustomerCenter, subscriptionManagementUrl } = await import(
    "@/features/billing/model/purchases"
  );
  if (await presentCustomerCenter()) return;
  await Linking.openURL((await subscriptionManagementUrl()) ?? platformSubscriptionsUrl());
}

/**
 * Email, plan, the Usage page (Free only: what is left today; Pro has no daily count to show,
 * owner 2026-12-06), and Storage: what the Library keeps of the plan's total,
 * opening Library, where files are deleted. Free opens the plans page (which also restores a
 * purchase); the paid plan shows its name and has its own row to manage the subscription
 * (RevenueCat's Customer Center, else the store's page).
 */
export function AccountSettingsSection() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const [upgradeVisible, setUpgradeVisible] = useState(false);
  const plan = planOf(user);
  const planName = t(planNameKey(plan));
  const storage = useLibraryStorage();

  return (
    <>
      <SettingsGroup label={t("settings.account")}>
        <SettingsValueRow icon="mail" title={t("settings.email")} value={user?.email ?? ""} />
        {plan !== "free" ? (
          <>
            <SettingsValueRow icon="credit-card" title={t("settings.plan_label")} value={planName} />
            <SettingsLinkRow
              icon="external-link"
              title={t("settings.manage_subscription")}
              onPress={() => void openSubscriptionManagement()}
            />
          </>
        ) : (
          <SettingsLinkRow
            icon="sparkles"
            title={t("settings.plan_label")}
            value={planName}
            onPress={() => setUpgradeVisible(true)}
            accent
          />
        )}
        {plan === "free" ? (
          <SettingsLinkRow
            icon="bar-chart"
            title={t("settings.usage_group")}
            href="/settings/usage"
          />
        ) : null}
        <SettingsLinkRow
          icon="hard-drive"
          title={t("settings.storage")}
          value={
            storage
              ? storageUsedOfTotal(storage.usedBytes, storage.limitBytes, user?.locale ?? "en", t)
              : undefined
          }
          href="/gallery"
        />
      </SettingsGroup>

      <UpgradeSheet
        visible={upgradeVisible}
        source="settings"
        onClose={() => setUpgradeVisible(false)}
      />
    </>
  );
}
