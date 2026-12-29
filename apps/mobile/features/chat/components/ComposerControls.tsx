import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import type { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { COMPOSER_CONTROL_SIZE, COMPOSER_FONT_SIZE, COMPOSER_INPUT_LINE_HEIGHT } from "@/features/chat/model/composerLogic";
import { useTypedExamples } from "@/features/chat/hooks/useTypedExamples";
import { useFirstRun } from "@/features/chat/model/firstRun";
import { MESSAGE_MAX_CHARS, messageChars } from "@/features/chat/model/messageLimit";
import { useHomeOnScreen } from "@/features/home/model/homeOnScreen";
import { selection as hapticSelection } from "@/lib/haptics";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { DYNAMIC_TYPE_MAX, Type } from "@/lib/theme/type";
import { IconButton } from "@/ui/controls/IconButton";
import { HeaderButton } from "@/ui/controls/HeaderButton";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";

type ComposerStyles = ReturnType<typeof makeChatComposerStyles>;

/** The row the scan hint adds above the field, so the thread can clear it. */
export const COMPOSER_SCAN_HINT_HEIGHT = 40;

/**
 * + opens the attach sheet; while voice is active the same slot cancels the take, as a filled
 * well the size of Send across the row (owner, 2026-12-05: the X must have a background).
 */
export function ComposerAttachButton({
  s,
  voiceActive,
  disabled,
  picking = false,
  onPress,
}: {
  s: ComposerStyles;
  voiceActive: boolean;
  /** An attachment cannot be added right now (a send is preparing or a reply streams). */
  disabled: boolean;
  /** A picked file is still being prepared: the button shows it is working. */
  picking?: boolean;
  onPress: () => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  if (voiceActive) {
    return (
      <IconButton
        testID="composer-attachment-button"
        name="close"
        size={IconSize.md}
        color={theme.text}
        well={COMPOSER_CONTROL_SIZE}
        wellColor={theme.composerWell}
        onPress={onPress}
        accessibilityLabel={t("chat.voice_cancel_a11y")}
      />
    );
  }
  return (
    <Pressable
      testID="composer-attachment-button"
      style={[s.attachBtn, disabled && s.controlDisabled]}
      onPress={onPress}
      disabled={disabled}
      hitSlop={{ top: 14, bottom: 14, left: 14, right: 14 }}
      accessibilityRole="button"
      accessibilityLabel={t("chat.attach_a11y")}
      accessibilityState={{ disabled, busy: picking }}
    >
      {picking ? (
        <ActivityIndicator size="small" color={theme.textTertiary} testID="composer-attachment-busy" />
      ) : (
        <Icon
          name="plus"
          size={IconSize.md}
          color={theme.text}
          testID="composer-attachment-add-icon"
        />
      )}
    </Pressable>
  );
}

/**
 * What the empty field asks: "Ask Recall" on the home, before a chat starts, and "Reply to
 * Recall" in a chat. The placeholder shows it and the field's label reads it, so a screen
 * reader and Voice Control name the field by the words on screen.
 */
export function useComposerPrompt(): string {
  const { t } = useTranslation();
  const onHome = useHomeOnScreen();
  return t(onHome ? "chat.placeholder_home" : "chat.placeholder");
}

/**
 * The empty field's placeholder, on the text box's one line (`bottom` is the field's
 * centring slack). The field's native placeholder wraps; this one stays on one line at
 * any language and text size and ends in an ellipsis. Screen readers hear the field's
 * own label instead. For an account that has never chatted, the home's box types examples in
 * its place (owner, 2026-12-29) until it is tapped or holds a photo or file.
 */
export function ComposerPlaceholder({ bottom, hasAttachment }: { bottom: number; hasAttachment: boolean }) {
  const theme = useTheme();
  const prompt = useComposerPrompt();
  const onHome = useHomeOnScreen();
  const firstRun = useFirstRun();
  const keyboardUp = useKeyboardHeight() > 0;
  const example = useTypedExamples(onHome && firstRun && !keyboardUp && !hasAttachment);
  return (
    <View
      style={[placeholderStyles.box, { bottom }]}
      pointerEvents="none"
      accessibilityElementsHidden
      importantForAccessibility="no-hide-descendants"
    >
      <Text
        testID="chat-composer-placeholder"
        style={[placeholderStyles.text, { color: theme.placeholder }]}
        numberOfLines={1}
        ellipsizeMode="tail"
        maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}
      >
        {example ?? prompt}
      </Text>
    </View>
  );
}

const placeholderStyles = StyleSheet.create({
  box: { position: "absolute", left: 0, right: 0 },
  text: { ...Type.body, fontSize: COMPOSER_FONT_SIZE, lineHeight: COMPOSER_INPUT_LINE_HEIGHT },
});

/** After an image-only paste: offer the math scanner instead. */
export function ComposerScanHint({
  s,
  onOpenScanner,
  onDismiss,
}: {
  s: ComposerStyles;
  onOpenScanner: () => void;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={s.scanHint}>
      <Text style={s.scanHintText}>{t("chat.math_paste_scan_hint")}</Text>
      <Pressable
        onPress={onOpenScanner}
        accessibilityRole="button"
        accessibilityLabel={t("chat.math_paste_scan_cta")}
        // A one-word link: reach the 44pt target around it.
        hitSlop={{ top: 12, bottom: 12, left: Space.xs, right: Space.xs }}
      >
        <Text style={s.scanHintCta}>{t("chat.math_paste_scan_cta")}</Text>
      </Pressable>
      <Pressable
        onPress={onDismiss}
        accessibilityRole="button"
        accessibilityLabel={t("common.close")}
        // A 16pt glyph: 14pt each side makes the 44pt target.
        hitSlop={14}
      >
        <Icon name="close" size={IconSize.xs} color={theme.textSecondary} />
      </Pressable>
    </View>
  );
}

/** In the page's corners, where the app's other back arrows stand. */
const topRowStyles = StyleSheet.create({ apart: { justifyContent: "space-between", marginHorizontal: -Space.sm } });

/**
 * The top of the math keyboard's page: back to the phone's keyboard on the left, clear-all on the
 * right. The row stays while the draft is empty (no clear button), so the first key or a clear
 * never moves the draft up or down.
 */
export function ComposerMathTopRow({ s, onBack, onClear }: { s: ComposerStyles; onBack: () => void; onClear?: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={[s.expandControlRow, topRowStyles.apart]} testID="composer-math-top-row">
      <HeaderButton
        icon="chevron-left"
        variant="plain"
        onPress={() => {
          hapticSelection();
          onBack();
        }}
        accessibilityLabel={t("chat.math_keyboard_back")}
        testID="math-keyboard-back"
      />
      {onClear ? <Pressable
        style={s.expandControl}
        onPress={() => {
          hapticSelection();
          onClear();
        }}
        accessibilityRole="button"
        accessibilityLabel={t("chat.math_clear_all")}
        testID="composer-math-clear"
      >
        <Icon name="close-circle" size={IconSize.sm} color={theme.textSecondary} />
      </Pressable> : null}
    </View>
  );
}

/** Opens a long draft in the full-height editor, and closes it again. */
export function ComposerExpandControl({
  s,
  expanded,
  onPress,
}: {
  s: ComposerStyles;
  expanded: boolean;
  onPress: () => void;
}) {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={s.expandControlRow}>
      <Pressable
        style={s.expandControl}
        onPress={onPress}
        accessibilityRole="button"
        accessibilityLabel={t(expanded ? "rich.collapse" : "rich.expand")}
        accessibilityState={{ expanded }}
        testID="composer-expand"
      >
        <Icon
          name={expanded ? "collapse" : "expand"}
          size={IconSize.sm}
          color={theme.textSecondary}
        />
      </Pressable>
    </View>
  );
}

/**
 * The lines under the field: a draft longer than a message may be (how long it is and the
 * most, while Send waits), then the send's own status (locating, sending). One line each:
 * the composer reserves COMPOSER_STATUS_LINE_HEIGHT for each that shows.
 */
export function ComposerStatusLines({ s, input, tooLong, sendStatus }: {
  s: ComposerStyles;
  input: string;
  tooLong: boolean;
  sendStatus?: string;
}) {
  return (
    <>
      {tooLong ? <ComposerTooLongNote s={s} input={input} /> : null}
      {sendStatus ? (
        <Text
          style={s.sendStatus}
          testID="composer-send-status"
          accessibilityRole="text"
          accessibilityLiveRegion="polite"
        >
          {sendStatus}
        </Text>
      ) : null}
    </>
  );
}

function ComposerTooLongNote({ s, input }: { s: ComposerStyles; input: string }) {
  const { t } = useTranslation();
  return (
    <Text
      style={[s.sendStatus, s.tooLongNote]}
      numberOfLines={1}
      adjustsFontSizeToFit
      minimumFontScale={0.8}
      maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}
      testID="composer-too-long"
      accessibilityRole="text"
      accessibilityLiveRegion="polite"
    >
      {t("chat.message_too_long", { chars: messageChars(input), max: MESSAGE_MAX_CHARS })}
    </Text>
  );
}
