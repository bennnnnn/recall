import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  SettingsGroup,
  SettingsMenuRow,
  SettingsPage,
  useSettingsAction,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { replyVoiceLabel, replyVoicesFor } from "@/features/speech/model/voices";
import { useVoicePreview } from "@/features/speech/hooks/useVoicePreview";
import { UpgradeSheet } from "@/features/billing/components/UpgradeSheet";
import { hasPlanFeature, planNameKey, type PlanFeature } from "@/lib/plan";

/**
 * Settings → Voice. One voice is saved on the account: the one a reply plays in when the user
 * taps Listen, and the one live talk speaks in (only the voices of the engine that reads the
 * app's language, so the voice picked is the voice heard). A pick says "Hi, I'm …" in the voice
 * picked (`useVoicePreview`). Read-aloud plays at normal speed: there is no speed setting
 * (owner, 2026-12-06), nor a switch for the phone's own voice (owner, 2026-12-26), which reads by
 * itself offline and once the day's natural voice is used (`speakPlainText`).
 *
 * The natural voices are a paid plan's (`speech_tts`): a plan without them hears the phone's own,
 * so the row says Pro, never a voice, and a pick saves nothing and opens the plans page.
 */
export default function VoiceSettingsScreen() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const action = useSettingsAction();
  const preview = useVoicePreview();
  const [plansOpen, setPlansOpen] = useState(false);
  /** True when the plan has `feature`; otherwise the plans page opens instead. */
  const planAllows = (feature: PlanFeature): boolean => {
    if (hasPlanFeature(user, feature)) return true;
    setPlansOpen(true);
    return false;
  };

  return (
    <>
      <SettingsPage>
        <SettingsGroup>
          <ReplyVoiceRow action={action} preview={preview} planAllows={planAllows} />
        </SettingsGroup>
      </SettingsPage>
      <UpgradeSheet visible={plansOpen} source="voice" onClose={() => setPlansOpen(false)} />
    </>
  );
}

/**
 * The voices of the engine that reads replies in the app's language, for Listen and live talk.
 * The voice heard is ticked and named (the first voice until one is picked); a pick says it.
 */
function ReplyVoiceRow({
  action,
  preview,
  planAllows,
}: {
  action: ReturnType<typeof useSettingsAction>;
  preview: ReturnType<typeof useVoicePreview>;
  planAllows: (feature: PlanFeature) => boolean;
}) {
  const { user, updateUser } = useAuth();
  const { t } = useTranslation();
  const replyVoices = replyVoicesFor(user?.locale);
  const options = useMemo(
    () => replyVoices.map((voice) => ({ key: voice.id, label: replyVoiceLabel(voice.id) })),
    [replyVoices],
  );
  const heard = user?.reply_voice_heard ?? null;
  const picked = user?.reply_voice ?? null;
  // A pick from another app language (George, now in Russian) is not in this list, and nothing
  // picked plays the first voice: the voice heard in its place is ticked.
  const ticked =
    picked && replyVoices.some((voice) => voice.id === picked) ? picked : (heard ?? replyVoices[0]?.id);
  const hears = hasPlanFeature(user, "speech_tts");
  return (
    <SettingsMenuRow
      title={t("settings.voice_reply")}
      value={!hears ? t(planNameKey("pro")) : ticked ? replyVoiceLabel(ticked) : undefined}
      options={options}
      selectedKey={hears && ticked ? ticked : ""}
      busy={action.busy === "reply_voice"}
      onSelect={(key) => {
        if (!planAllows("speech_tts")) return;
        void action.run("reply_voice", () => updateUser({ reply_voice: key })).then((saved) => {
          if (saved) preview(key);
        });
      }}
    />
  );
}
