import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { SettingsMenuRow, useSettingsAction } from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { replyVoiceLabel, replyVoicesFor } from "@/features/speech/model/voices";
import { useVoicePreview } from "@/features/speech/hooks/useVoicePreview";
import { UpgradeSheet } from "@/features/billing/components/UpgradeSheet";
import { hasPlanFeature, planNameKey } from "@/lib/plan";

/**
 * Settings → Voice: a row that opens the list of voices, with no page of its own (owner,
 * 2026-12-26). One voice is saved on the account: the one a reply plays in when the user taps
 * Listen, and the one live talk speaks in (only the voices of the engine that reads the app's
 * language, so the voice picked is the voice heard). The voice heard is ticked and named, the
 * first one until one is picked; a pick says "Hi, I'm …" in it (`useVoicePreview`). Read-aloud
 * plays at normal speed: there is no speed setting (owner, 2026-12-06), nor a switch for the
 * phone's own voice (owner, 2026-12-26), which reads by itself offline and once the day's natural
 * voice is used (`speakPlainText`).
 *
 * The natural voices are a paid plan's (`speech_tts`): a plan without them hears the phone's own,
 * so the row says Pro, never a voice, and a pick saves nothing and opens the plans page.
 */
export function VoiceSettingsRow() {
  const { user, updateUser } = useAuth();
  const { t } = useTranslation();
  const action = useSettingsAction();
  const preview = useVoicePreview();
  const [plansOpen, setPlansOpen] = useState(false);
  const replyVoices = replyVoicesFor(user?.locale);
  const options = useMemo(
    () => replyVoices.map((voice) => ({ key: voice.id, label: replyVoiceLabel(voice.id) })),
    [replyVoices],
  );
  // A pick from another app language (George, now in Russian) is not in this list, and nothing
  // picked plays the first voice: the voice heard in its place is ticked. Just
  // switched, the server has not said which that is: none is named until it has.
  const ticked = [user?.reply_voice, user?.reply_voice_heard ?? replyVoices[0]?.id].find((id) =>
    replyVoices.some((voice) => voice.id === id));
  const hears = hasPlanFeature(user, "speech_tts");
  return (
    <>
      <SettingsMenuRow
        icon="volume"
        title={t("settings.voice")}
        accessibilityHint={t("settings.voice_summary")}
        value={!hears ? t(planNameKey("pro")) : ticked ? replyVoiceLabel(ticked) : undefined}
        options={options}
        selectedKey={hears && ticked ? ticked : ""}
        busy={action.busy === "reply_voice"}
        onSelect={(key) => {
          if (!hears) {
            setPlansOpen(true);
            return;
          }
          const say = preview(key);
          void action.run("reply_voice", () => updateUser({ reply_voice: key })).then((saved) => {
            if (saved) say();
          });
        }}
      />
      <UpgradeSheet visible={plansOpen} source="voice" onClose={() => setPlansOpen(false)} />
    </>
  );
}
