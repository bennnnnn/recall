import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";

import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsMenuRow,
  SettingsPage,
  SettingsSwitchRow,
  useSettingSave,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useAccountViewOwner } from "@/hooks/useAccountViewOwner";
import { usePushSwitches } from "@/features/account/hooks/usePushSwitches";
import { getSessionGeneration } from "@/lib/auth/session";
import { minutesFromTime, timeFromMinutes } from "@/lib/datetime/clockDial";
import { formatMinuteOfDay } from "@/lib/datetime/format";
import {
  DEFAULT_REMINDER_LEAD_MINUTES,
  normalizeReminderLeadMinutes,
  REMINDER_LEAD_OPTIONS,
} from "@/features/todos/model/reminderTiming";
import { type User } from "@/lib/api";
import { createListenerSet } from "@/lib/listenerSet";
import { showPermissionOff } from "@/lib/permissionOff";
import { alertDialog } from "@/ui/overlay/dialogs";
import { TimePickerDialog } from "@/ui/pickers/TimePickerDialog";

const DEFAULT_QUIET_START = 1320;
const DEFAULT_QUIET_END = 420;

/**
 * Each push kind and its switch. Every one stands alone: no switch turns another on or off
 * (owner, 2026-12-24).
 */
const PUSH_KINDS = {
  push_reminders_enabled: "settings.push_reminders",
  // An answer that finished after the phone left, and a nudge back after a few quiet days.
  push_answers_enabled: "settings.push_answers",
  push_suggestions_enabled: "settings.push_suggestions",
} as const satisfies Partial<Record<keyof User, string>>;
type PushKind = keyof typeof PUSH_KINDS;

/** Pushes on for `kind` alone: the others were shown off. */
function onlyKind(kind: PushKind): Partial<User> {
  return {
    push_notifications_enabled: true,
    push_reminders_enabled: false,
    push_answers_enabled: false,
    push_suggestions_enabled: false,
    [kind]: true,
  };
}

let pending: { session: number; action: string } | null = null;
const listeners = createListenerSet();

export default function NotificationsSettingsScreen() {
  const view = useAccountViewOwner();
  return <NotificationsSettingsContent key={view.key} isCurrentView={view.isCurrent} />;
}

function NotificationsSettingsContent({ isCurrentView }: { isCurrentView: () => boolean }) {
  const { token, user, updateUser, profileValidated } = useAuth();
  const { t } = useTranslation();
  const [reminderLeadMinutes, setReminderLeadMinutesState] = useState(
    DEFAULT_REMINDER_LEAD_MINUTES,
  );
  const [pickingQuiet, setPickingQuiet] = useState<"start" | "end" | null>(null);
  const session = getSessionGeneration();
  const busyAction = useSyncExternalStore(listeners.subscribe, () => pending?.session === session ? pending.action : null);
  const sameAccount = useCallback(() => Boolean(token) && session === getSessionGeneration(), [token, session]);
  const isCurrent = useCallback(() => isCurrentView() && sameAccount(), [isCurrentView, sameAccount]);
  const begin = useCallback((action: string) => {
    if (!token || !isCurrent() || pending?.session === session) return null;
    const request = { session, action };
    pending = request;
    listeners.emit();
    return request;
  }, [token, isCurrent, session]);
  const finish = useCallback((request: NonNullable<typeof pending>) => {
    if (pending === request) { pending = null; listeners.emit(); }
  }, []);
  const feedback = useActionFeedbackOptional();
  // A switch saves at once and in order; a tap on a page another account replaced does nothing.
  const save = useSettingSave();
  const saveIfCurrent = useCallback((patch: Partial<User>) => {
    if (isCurrent()) save(patch);
  }, [isCurrent, save]);

  const reportError = useCallback((key: string) => {
    if (!isCurrent()) return;
    if (feedback) feedback.error(t(key));
    else void alertDialog({ title: t("common.error"), message: t(key) });
  }, [isCurrent, feedback, t]);

  const acquirePushMutation = useCallback(() => {
    const request = begin("push");
    return request ? () => finish(request) : null;
  }, [begin, finish]);
  const saveOnlyKind = useCallback((kind: PushKind) => updateUser(onlyKind(kind)), [updateUser]);
  const reportPushDenied = useCallback((askAgain: (() => void) | null) => {
    showPermissionOff(feedback, "notifications", askAgain);
  }, [feedback]);
  const reportPushError = useCallback(() => reportError("settings.push_register_failed"), [reportError]);
  const push = usePushSwitches<PushKind>({
    token,
    // A placeholder until the server's profile is in (`cachedUser.ts`): unknown, never off.
    serverEnabled: profileValidated ? (user?.push_notifications_enabled ?? true) : null,
    isCurrentView: isCurrent,
    saveOnly: saveOnlyKind,
    acquireMutation: acquirePushMutation,
    onPermissionDenied: reportPushDenied,
    onError: reportPushError,
  });

  // The lead time is the server's (users.reminder_lead_minutes): it works out each reminder's time.
  useEffect(() => {
    if (isCurrent() && user?.reminder_lead_minutes != null) {
      setReminderLeadMinutesState(normalizeReminderLeadMinutes(user.reminder_lead_minutes));
    }
  }, [isCurrent, user?.reminder_lead_minutes]);

  // Quiet hours start on for a new account (the owner's call, 2026-11-11).
  const quietEnabled = user?.quiet_hours_enabled !== false;
  const quietStart = user?.quiet_hours_start_minute ?? DEFAULT_QUIET_START;
  const quietEnd = user?.quiet_hours_end_minute ?? DEFAULT_QUIET_END;

  const saveReminderLead = useCallback(async (minutes: number) => {
    const request = begin("lead");
    if (!request) return;
    const previous = reminderLeadMinutes;
    const normalized = normalizeReminderLeadMinutes(minutes);
    try {
      setReminderLeadMinutesState(normalized);
      await updateUser({ reminder_lead_minutes: normalized });
    } catch {
      if (sameAccount()) setReminderLeadMinutesState(previous);
      reportError("settings.setting_save_failed");
    } finally { finish(request); }
  }, [begin, reminderLeadMinutes, updateUser, sameAccount, reportError, finish]);

  // The dialog keeps its title and time through the closing fade.
  const [quietShown, setQuietShown] = useState<"start" | "end">("start");
  const openQuietPicker = useCallback(
    (which: "start" | "end") => {
      if (!isCurrent()) return;
      setQuietShown(which);
      setPickingQuiet(which);
    },
    [isCurrent],
  );

  const saveQuietMinutes = useCallback(
    async (which: "start" | "end", minutes: number) => {
      const request = begin(`quiet-${which}`);
      if (!request) return;
      try {
        if (which === "start") {
          await updateUser({ quiet_hours_start_minute: minutes });
        } else {
          await updateUser({ quiet_hours_end_minute: minutes });
        }
      } catch {
        reportError("settings.setting_save_failed");
      } finally {
        finish(request);
      }
    },
    [begin, updateUser, reportError, finish],
  );

  const kindIsOn = (kind: PushKind) =>
    push.turningOn ? push.turningOn === kind : push.live && (user?.[kind] ?? true);
  const kindSwitch = (kind: PushKind) => (
    <SettingsSwitchRow
      title={t(PUSH_KINDS[kind])}
      value={kindIsOn(kind)}
      // Held until the phone's permission is known, and while its permission flow or, before one, a
      // time row's save runs: never a tap that does nothing.
      disabled={push.checking || busyAction === "push" || (!push.live && busyAction !== null)}
      onValueChange={(on) => {
        if (on && !push.live) return push.turnOn(kind);
        saveIfCurrent({ [kind]: on });
      }}
    />
  );

  return (
    <>
      <SettingsPage>
        <SettingsGroup label={t("settings.push_group")}>
          {kindSwitch("push_reminders_enabled")}
          {kindIsOn("push_reminders_enabled") ? (
            <SettingsMenuRow
              title={t("settings.reminder_lead")}
              value={t("settings.reminder_lead_value", { count: reminderLeadMinutes })}
              options={REMINDER_LEAD_OPTIONS.map((minutes) => ({
                key: String(minutes),
                label: t("settings.reminder_lead_value", { count: minutes }),
              }))}
              selectedKey={String(reminderLeadMinutes)}
              disabled={busyAction !== null}
              busy={busyAction === "lead"}
              onSelect={(key) => void saveReminderLead(Number(key))}
            />
          ) : null}
        </SettingsGroup>

        <SettingsGroup>
          {kindSwitch("push_answers_enabled")}
          {kindSwitch("push_suggestions_enabled")}
        </SettingsGroup>

        <SettingsGroup>
          <SettingsSwitchRow
            title={t("settings.quiet_hours")}
            subtitle={t("settings.quiet_hours_desc")}
            value={quietEnabled}
            onValueChange={(v) => saveIfCurrent({ quiet_hours_enabled: v })}
          />
          {quietEnabled ? (
            <>
              <SettingsLinkRow
                title={t("settings.quiet_hours_start")}
                value={formatMinuteOfDay(quietStart)}
                disabled={busyAction !== null}
                busy={busyAction === "quiet-start"}
                onPress={() => openQuietPicker("start")}
              />
              <SettingsLinkRow
                title={t("settings.quiet_hours_end")}
                value={formatMinuteOfDay(quietEnd)}
                disabled={busyAction !== null}
                busy={busyAction === "quiet-end"}
                onPress={() => openQuietPicker("end")}
              />
            </>
          ) : null}
        </SettingsGroup>
      </SettingsPage>

      <TimePickerDialog
        visible={pickingQuiet !== null && quietEnabled}
        title={t(quietShown === "end" ? "settings.quiet_hours_end" : "settings.quiet_hours_start")}
        value={timeFromMinutes(quietShown === "end" ? quietEnd : quietStart)}
        onCancel={() => setPickingQuiet(null)}
        onConfirm={(time) => {
          const which = pickingQuiet;
          setPickingQuiet(null);
          if (which) void saveQuietMinutes(which, minutesFromTime(time));
        }}
      />
    </>
  );
}
