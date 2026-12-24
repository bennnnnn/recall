/** The action rows under a chat message: copy for a sent one; copy, read aloud, thumbs and regenerate for a reply. */
import { useState, useSyncExternalStore, type ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAuthToken, useAuthUserReader } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { FeedbackReasonSheet } from "@/features/chat/components/FeedbackReasonSheet";
import type { RateReply } from "@/features/chat/model/replyFeedback";
import { PLANS_PROFILE_STALE_MS, useRereadProfile } from "@/contexts/profileReread";
import {
  readAloudIsCut,
  readReplyAloud,
  stopReadingAloud,
  type ReadAloudResume,
} from "@/features/speech/model/pronunciation";
import { readAloudSession } from "@/features/speech/model/readAloudSession";
import { listenVoiceKey } from "@/features/speech/model/voices";
import type { Feedback, FeedbackDetail } from "@/lib/api/types";
import { systemConfirmsCopy } from "@/lib/clipboard";
import { extractPrimaryCopyText } from "@/lib/copyBlock";
import { notifySuccess, notifyWarning, tap } from "@/lib/haptics";
import { speechLocale } from "@/lib/i18n/languages";
import { hasPlanFeature } from "@/lib/plan";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { Space } from "@/lib/theme/space";
import type { Theme } from "@/lib/theme/colors";
import { messageActionInk } from "@/features/chat/model/messageActionInk";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { useCopyText } from "@/ui/share/useCopyText";

/**
 * Each action's drawn size: a slim row under a reply, smaller, lighter icons set closer
 * together (the owner, 2026-12-14). Under the 44 pt touch minimum; the hit slop makes it up.
 */
const ACTION_SIZE = 34;
/** The slop that brings each action's touch target past the platform minimum (`Space.minTouch`). */
const ACTION_HIT_SLOP = (Space.minTouch - ACTION_SIZE) / 2 + 1;
const ACTION_ICON_SIZE = IconSize.xsm;

/** Copy `text`, show the check and say "Copied" where the system does not; a refused copy
 * says so. */
function useCopyAction(text: string) {
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const { copied, copy } = useCopyText(() =>
    reportRecoverableError(feedback, t("share.copy_failed")),
  );
  return {
    copied,
    // The copy already played its haptic: the toast adds none.
    copy: () =>
      void copy(text).then((done) => {
        if (done && !systemConfirmsCopy()) feedback?.success(t("common.copied"), { haptic: false });
      }),
  };
}

/**
 * A reply's thumbs: up thanks the user; down, once saved, opens the reasons sheet, whose
 * Submit saves the reasons and note and thanks them. Clearing a thumb says nothing. The sheet belongs to
 * the reply it opened for, so a recycled row never shows another reply's, and it is mounted
 * only once a row has opened it: no reply row carries a closed sheet's hooks.
 */
function useRating(messageId: string, feedback: Feedback, onFeedback: RateReply | undefined) {
  const { t } = useTranslation();
  const toast = useActionFeedbackOptional();
  const [reasonFor, setReasonFor] = useState<string | null>(null);
  // The reply the sheet was last opened for; kept after it closes, so it slides away.
  const [sheetFor, setSheetFor] = useState<string | null>(null);

  const rate = (dir: "up" | "down") => {
    const next = feedback === dir ? null : dir;
    const sent = onFeedback?.(messageId, next) ?? false;
    if (next === "up") notifySuccess();
    else if (next === "down") notifyWarning();
    else tap();
    if (!sent) return;
    // The thumb played its haptic: the toast adds none.
    if (next === "up") toast?.success(t("chat.feedback_thanks"), { haptic: false });
    else if (next === "down") {
      setReasonFor(messageId);
      setSheetFor(messageId);
    }
  };

  const submitReason = (detail: FeedbackDetail) => {
    setReasonFor(null);
    if (onFeedback?.(messageId, "down", detail)) toast?.success(t("chat.feedback_thanks"));
  };

  return {
    rate,
    reasonSheet:
      sheetFor === messageId ? (
        <FeedbackReasonSheet
          visible={reasonFor === messageId}
          onClose={() => setReasonFor(null)}
          onSubmit={submitReason}
        />
      ) : null,
  };
}

function ActionButton({
  label,
  onPress,
  disabled,
  busy,
  selected,
  children,
}: {
  label: string;
  onPress: () => void;
  disabled?: boolean;
  /** Regenerate's spinner: announced as disabled and busy. */
  busy?: boolean;
  /** A toggle drawn filled while on (a rating, read aloud): announced as selected. */
  selected?: boolean;
  children: ReactNode;
}) {
  return (
    <Pressable
      style={a.btn}
      onPress={onPress}
      hitSlop={ACTION_HIT_SLOP}
      disabled={disabled}
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={
        busy == null && selected == null ? undefined : { selected, ...(busy == null ? null : { disabled: busy, busy }) }
      }
    >
      {children}
    </Pressable>
  );
}

function CopyButton({ copied, onPress, disabled, theme }: {
  copied: boolean;
  onPress: () => void;
  disabled: boolean;
  theme: Theme;
}) {
  const { t } = useTranslation();
  return (
    <ActionButton label={t("common.copy")} onPress={onPress} disabled={disabled}>
      <Icon
        name={copied ? "check" : "copy"}
        size={ACTION_ICON_SIZE}
        color={copied ? theme.primary : messageActionInk(theme)}
      />
    </ActionButton>
  );
}

export function UserActions({
  content,
  theme,
}: {
  content: string;
  theme: Theme;
}) {
  const { copied, copy } = useCopyAction(content);
  return (
    <View style={a.userRow}>
      <CopyButton
        copied={copied}
        onPress={copy}
        disabled={!content.trim()}
        theme={theme}
      />
    </View>
  );
}

/**
 * Read a reply aloud, or stop it. The reading belongs to the read-aloud session (and its
 * player over the composer), not to this row: it goes on while the reply scrolls away, and
 * a row reused for another reply never shows the Stop of the one it showed before. The row
 * re-renders only when it starts or stops being the reply read, not on every progress tick.
 */
function useReadAloud(messageId: string, markdown: string) {
  const { t } = useTranslation();
  // Read on press, not subscribed: a profile or quota patch must not re-render every reply's row.
  const readUser = useAuthUserReader();
  const token = useAuthToken();
  const rereadProfile = useRereadProfile();
  const feedbackApi = useActionFeedbackOptional();
  const speaking = useSyncExternalStore(
    readAloudSession.subscribe,
    () => readAloudSession.get()?.messageId === messageId,
  );

  const toggleSpeaking = async () => {
    if (speaking) {
      stopReadingAloud();
      return;
    }
    tap();
    if (readAloudIsCut(markdown)) feedbackApi?.info(t("chat.read_aloud_cut"));
    await read();
  };

  /** Read the reply, from its start or (Retry) from the clip a reading stopped at. */
  const read = async (resume?: ReadAloudResume) => {
    // The natural (cloud) voice is a paid feature the server enforces; other
    // plans read with the phone's own voice, which never reaches the server.
    const user = readUser();
    const cloudVoice = hasPlanFeature(user, "speech_tts");
    const result = await readReplyAloud(messageId, markdown, speechLocale(user?.locale), {
      token: cloudVoice ? token : null,
      preferCloud: cloudVoice,
      // The server plays the account's voices; a change of either must not replay a cached clip.
      voice: listenVoiceKey(user),
      resume,
      onDeviceVoice: () => feedbackApi?.info(t("chat.read_aloud_device_voice")),
      // A stale plan (a Pro that lapsed elsewhere): the phone's voice still reads; the account is
      // read again, so the next reading asks for no voice the plan lacks.
      onPlanRefused: () => rereadProfile(PLANS_PROFILE_STALE_MS),
    });
    if (result.ok) return;
    if (result.reason === "cut" || result.reason === "rate_limited") {
      // Part of the reply was read: Retry goes on from the first clip not heard (after a
      // minute's limit too: never the whole reply again, read and billed twice).
      const retry = () => {
        tap();
        void read(result.resume);
      };
      const message = t(result.reason === "rate_limited" ? "common.rate_limited" : "chat.read_aloud_rest_failed");
      if (feedbackApi) feedbackApi.error(message, { action: { label: t("common.retry"), onPress: retry } });
      else reportRecoverableError(null, message);
      return;
    }
    reportRecoverableError(
      feedbackApi,
      result.reason === "unavailable" ? t("chat.read_aloud_unavailable_body") : t("chat.read_aloud_failed_body"),
    );
  };

  return { speaking, toggleSpeaking };
}

export function AssistantActions({
  messageId,
  markdown,
  feedback,
  onFeedback,
  onRegenerate,
  regenerating = false,
  theme,
  thumbsOnly = false,
}: {
  messageId: string;
  markdown: string;
  feedback: Feedback;
  onFeedback?: RateReply;
  onRegenerate?: () => void;
  regenerating?: boolean;
  theme: Theme;
  /** Image-only replies: thumbs only (no copy / speak / regenerate). */
  thumbsOnly?: boolean;
}) {
  const { t } = useTranslation();
  const copyPayload = extractPrimaryCopyText(markdown);
  const { copied, copy } = useCopyAction(copyPayload);
  const { speaking, toggleSpeaking } = useReadAloud(messageId, markdown);
  const { rate, reasonSheet } = useRating(messageId, feedback, onFeedback);

  return (
    <View style={a.row} testID="reply-actions">
      {!thumbsOnly ? (
        <>
          <CopyButton
            copied={copied}
            onPress={copy}
            disabled={!copyPayload.trim()}
            theme={theme}
          />
          <ActionButton
            label={t("chat.read_aloud_a11y")}
            onPress={() => void toggleSpeaking()}
            disabled={!markdown.trim()}
            selected={speaking}
          >
            <Icon
              name="volume"
              filled={speaking}
              size={ACTION_ICON_SIZE}
              color={speaking ? theme.primary : messageActionInk(theme)}
            />
          </ActionButton>
        </>
      ) : null}
      <ActionButton label={t("chat.thumbs_up_a11y")} onPress={() => rate("up")} selected={feedback === "up"}>
        <Icon
          name="thumbs-up"
          filled={feedback === "up"}
          size={ACTION_ICON_SIZE}
          // Green for a good reply, red for a bad one: the accent read as red beside 👎.
          color={feedback === "up" ? theme.success : messageActionInk(theme)}
        />
      </ActionButton>
      <ActionButton label={t("chat.thumbs_down_a11y")} onPress={() => rate("down")} selected={feedback === "down"}>
        <Icon
          name="thumbs-down"
          filled={feedback === "down"}
          size={ACTION_ICON_SIZE}
          color={feedback === "down" ? theme.danger : messageActionInk(theme)}
        />
      </ActionButton>
      {!thumbsOnly && onRegenerate ? (
        <ActionButton
          label={t("chat.regenerate_a11y")}
          onPress={() => {
            tap();
            onRegenerate();
          }}
          disabled={regenerating}
          busy={regenerating}
        >
          {regenerating ? (
            <ActivityIndicator size="small" color={theme.primary} />
          ) : (
            <Icon name="refresh" size={ACTION_ICON_SIZE} color={messageActionInk(theme)} />
          )}
        </ActionButton>
      ) : null}
      {reasonSheet}
    </View>
  );
}

/** The minimum height of the slot an assistant's action row sits in. */
export const MESSAGE_ACTION_ROW_HEIGHT = ACTION_SIZE;

const a = StyleSheet.create({
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: 2,
    marginTop: Space.xxs,
    // The first icon starts on the text's left edge: its button's own inset hangs outside it.
    marginLeft: -(ACTION_SIZE - ACTION_ICON_SIZE) / 2,
  },
  userRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "flex-end",
    gap: 2,
    marginTop: Space.xxs,
    marginRight: 2,
  },
  btn: {
    width: ACTION_SIZE,
    height: ACTION_SIZE,
    alignItems: "center",
    justifyContent: "center",
  },
});
