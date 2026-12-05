import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  SettingsGroup,
  SettingsMenuRow,
  SettingsPage,
  SettingsSwitchRow,
  useSettingsAction,
} from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import {
  getSpeechRate,
  setSpeechRate,
  SPEECH_RATES,
  type SpeechRate,
} from "@/features/speech/model/speechRate";
import {
  getTtsModel,
  setTtsModel,
  TTS_DEVICE_MODEL,
  TTS_QUALITY_MODEL,
} from "@/features/speech/model/ttsPreference";
import {
  replyVoiceLabel,
  replyVoicesFor,
  USER_VOICES,
  voiceLabel,
} from "@/features/speech/model/voices";
import { useVoicePreview } from "@/features/speech/hooks/useVoicePreview";
import { UpgradeSheet } from "@/features/billing/components/UpgradeSheet";
import { numberFormat } from "@/lib/money/format";
import { hasPlanFeature, type PlanFeature } from "@/lib/plan";

const DEFAULT_VOICE = "default";
// The TTS menu's row that saves null: a reply follows the live talk voice ("Same as live talk").

/**
 * Settings → Voice. Two voices are saved on the account: TTS, the one a reply plays in when the
 * user taps Listen (only the voices of the model that plays replies in the app's language, so
 * the voice picked is the voice heard), and live talk's. A pick says "Hi, I'm …" in the voice
 * picked (`useVoicePreview`). Speed and the phone's voice are this phone's.
 *
 * The natural reply voices (turning the phone's own voice off asks for them) and the live talk
 * voices are a paid plan's (`speech_tts`, `live_talk`): on a plan without them a pick saves
 * nothing and opens the plans page, where it was saved and said nothing.
 */
export default function VoiceSettingsScreen() {
  const { user, updateUser } = useAuth();
  const { t, i18n } = useTranslation();
  const action = useSettingsAction();
  const preview = useVoicePreview();
  const [rate, setRate] = useState<SpeechRate>(1);
  const [onDevice, setOnDevice] = useState(false);
  const [plansOpen, setPlansOpen] = useState(false);
  /** True when the plan has `feature`; otherwise the plans page opens instead. */
  const planAllows = (feature: PlanFeature): boolean => {
    if (hasPlanFeature(user, feature)) return true;
    setPlansOpen(true);
    return false;
  };

  useEffect(() => {
    let active = true;
    void Promise.all([getSpeechRate(), getTtsModel()]).then(([savedRate, model]) => {
      if (!active) return;
      setRate(savedRate);
      setOnDevice(model === TTS_DEVICE_MODEL);
    });
    return () => {
      active = false;
    };
  }, []);

  const voiceOptions = useMemo(
    () => [
      { key: DEFAULT_VOICE, label: t("settings.voice_default") },
      ...USER_VOICES.map((voice) => ({ key: voice, label: voiceLabel(voice) })),
    ],
    [t],
  );
  const rateLabel = useMemo(() => {
    const format = numberFormat(i18n.language);
    return (value: number) => `${format.format(value)}×`;
  }, [i18n.language]);
  const rateOptions = SPEECH_RATES.map((value) => ({
    key: String(value),
    label: rateLabel(value),
  }));

  const voice = user?.tts_voice ?? null;

  return (
    <>
      <SettingsPage>
        {/* Listen (TTS) and everything that shapes it together, then live talk on its own
            (owner, 2026-11-27). */}
        <SettingsGroup>
          <ReplyVoiceRow action={action} preview={preview} planAllows={planAllows} />
          <SettingsMenuRow
            title={t("settings.voice_speed")}
            value={rateLabel(rate)}
            options={rateOptions}
            selectedKey={String(rate)}
            onSelect={(key) => {
              const next = SPEECH_RATES.find((value) => String(value) === key);
              if (next === undefined) return;
              setRate(next);
              void setSpeechRate(next);
            }}
          />
          <SettingsSwitchRow
            title={t("settings.voice_on_device")}
            subtitle={t("settings.voice_on_device_summary")}
            value={onDevice}
            onValueChange={(next) => {
              // The phone's own voice is every plan's; turning it off asks for the natural one.
              if (!next && !planAllows("speech_tts")) return;
              setOnDevice(next);
              void setTtsModel(next ? TTS_DEVICE_MODEL : TTS_QUALITY_MODEL);
            }}
          />
        </SettingsGroup>

        <SettingsGroup>
          <SettingsMenuRow
            title={t("settings.voice_live")}
            value={voice ? voiceLabel(voice) : t("settings.voice_default")}
            options={voiceOptions}
            selectedKey={voice ?? DEFAULT_VOICE}
            busy={action.busy === "voice"}
            onSelect={(key) => {
              if (!planAllows("live_talk")) return;
              const next = USER_VOICES.find((candidate) => candidate === key) ?? null;
              void action.run("voice", () => updateUser({ tts_voice: next })).then((saved) => {
                // Default is the server's voice: nothing on the phone names it, so it says nothing.
                if (saved && next) preview("live", next);
              });
            }}
          />
        </SettingsGroup>
      </SettingsPage>
      <UpgradeSheet visible={plansOpen} source="voice" onClose={() => setPlansOpen(false)} />
    </>
  );
}

/**
 * TTS: the voices of the model that plays replies in the app's language. The voice heard is
 * ticked and named (the first voice until one is picked); a pick says it. There is no "Same as
 * live talk": Listen's models lack the live voices, so it played another voice (owner, 2026-11-27).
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
  return (
    <SettingsMenuRow
      title={t("settings.voice_reply")}
      value={heard ? replyVoiceLabel(heard) : t("settings.voice_default")}
      options={options}
      selectedKey={ticked}
      busy={action.busy === "reply_voice"}
      onSelect={(key) => {
        if (!planAllows("speech_tts")) return;
        void action.run("reply_voice", () => updateUser({ reply_voice: key })).then((saved) => {
          if (saved) preview("reply", key);
        });
      }}
    />
  );
}
