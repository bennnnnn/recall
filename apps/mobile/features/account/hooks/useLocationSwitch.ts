import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { useSettingSave } from "@/features/account/components/settingsUi";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import { requestDeviceGeo } from "@/lib/deviceLocation";
import { canUseDeviceLocation } from "@/lib/expoRuntime";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { showPermissionOff } from "@/lib/permissionOff";
import { alertDialog } from "@/ui/overlay/dialogs";

/**
 * Data controls' Location switch. Off saves at once. On reads the phone first (its
 * permission sheet, then a fix): the switch shows on while it does, saves the place when
 * the phone gives one, and goes back when it says no, in red with a way to allow it, or when no
 * place is found, with a word. No spinner in its place. A place found after the visit ended is still saved (it
 * was asked for); a dialog or a word is said only on the visit that asked.
 */
export function useLocationSwitch(): { on: boolean; toggle: (enabled: boolean) => void } {
  const { user } = useAuth();
  const { t } = useTranslation();
  const save = useSettingSave();
  const feedback = useActionFeedbackOptional();
  const { isCurrent } = useAccountViewOwner();
  const [shown, setShown] = useState<boolean | null>(null);
  const reading = useRef(false);

  const toggle = (enabled: boolean) => {
    if (reading.current) return;
    if (!enabled) {
      save({ location_enabled: false, location: null });
      return;
    }
    if (!canUseDeviceLocation()) {
      void alertDialog({ title: t("common.error"), message: t("settings.location_expo_go") });
      return;
    }
    reading.current = true;
    setShown(true);
    void requestDeviceGeo()
      .then((result) => {
        if (result.status === "granted") {
          // A fix whose place name failed (offline, a geocoder error) still turns Location
          // on, as a chat's fix does; the sync on opening names the place.
          const label = result.geo.label?.trim() || null;
          save(label ? { location_enabled: true, location: label } : { location_enabled: true });
        } else if (!isCurrent()) return;
        else if (result.status === "denied" || result.status === "blocked") {
          showPermissionOff(feedback, "location", result.status === "denied" ? () => toggle(true) : null);
        }
        // No fix: Location is off (on Android, a no to the phone's "Turn on location") or the
        // signal is weak. Saying "try again" would not help while it is off.
        else if (result.status === "no_fix") reportRecoverableError(feedback, t("settings.location_no_fix"));
        else reportRecoverableError(feedback, t("settings.location_not_found"));
      })
      .finally(() => {
        reading.current = false;
        setShown(null);
      });
  };

  return { on: shown ?? user?.location_enabled === true, toggle };
}
