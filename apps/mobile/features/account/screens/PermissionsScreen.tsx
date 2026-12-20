import { useCallback, useState } from "react";
import { useFocusEffect } from "expo-router";
import { useTranslation } from "react-i18next";

import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsPage,
  SettingsValueRow,
} from "@/features/account/components/settingsUi";
import {
  DEVICE_PERMISSIONS,
  type DevicePermission,
  type PermissionState,
  permissionLabel,
  readPermission,
} from "@/features/account/model/permissions";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { openDeviceSettings } from "@/ui/overlay/dialogs";

const permissions = Object.keys(DEVICE_PERMISSIONS) as DevicePermission[];

export default function PermissionsScreen() {
  const { t } = useTranslation();
  const [access, setAccess] = useState<Partial<Record<DevicePermission, PermissionState>>>({});
  useFocusEffect(useCallback(() => {
    let version = 0;
    const refresh = () => {
      const request = ++version;
      for (const kind of permissions) {
        void readPermission(kind).then((value) => {
          if (request === version) setAccess((current) => ({ ...current, [kind]: value }));
        });
      }
    };
    refresh();
    const unsubscribe = onAppStateChange((_, returned) => { if (returned) refresh(); });
    return () => { version++; unsubscribe(); };
  }, []));

  return (
    <SettingsPage>
      <SettingsGroup>
        {permissions.map((kind) => {
          const state = access[kind];
          return (
            <SettingsValueRow
              key={kind}
              title={t(DEVICE_PERMISSIONS[kind])}
              value={state ? permissionLabel(state, t) : t("common.loading")}
            />
          );
        })}
      </SettingsGroup>
      <SettingsGroup>
        <SettingsLinkRow
          title={t("common.open_settings")}
          onPress={() => void openDeviceSettings()}
        />
      </SettingsGroup>
    </SettingsPage>
  );
}
