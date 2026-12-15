import { StyleSheet } from "react-native";

import {
  COMPOSER_CONTROL_SIZE,
  COMPOSER_FONT_SIZE,
  COMPOSER_INPUT_LINE_HEIGHT,
  COMPOSER_INPUT_MAX_HEIGHT,
} from "@/features/chat/model/composerLogic";
import { Layer } from "@/lib/theme/layer";
import { shadowRaised } from "@/lib/theme/shadow";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

const COMPOSER_VERTICAL_PADDING = 6;

export function makeChatComposerStyles(theme: Theme) {
  return StyleSheet.create({
    composerBlock: {
      position: "absolute",
      left: 0,
      right: 0,
      zIndex: Layer.composer,
      overflow: "visible",
      backgroundColor: "transparent",
      paddingHorizontal: Space.md,
      paddingTop: Space.xxs,
    },
    composerBlockExpanded: {
      zIndex: Layer.composerExpanded,
      backgroundColor: theme.bg,
    },
    expandedFill: { flex: 1, minHeight: 0 },
    bottomFade: {
      position: "absolute",
      left: -Space.md,
      right: -Space.md,
      zIndex: 0,
    },
    composerAnchor: { position: "relative", overflow: "visible", zIndex: 1 },
    composer: { paddingVertical: COMPOSER_VERTICAL_PADDING, overflow: "visible" },
    inputStack: { position: "relative", overflow: "visible" },
    inputWrap: {
      // Attachments and the row (+, field, buttons) share one white card, lifted by its shadow.
      backgroundColor: theme.composerBg,
      borderRadius: Radius.composer,
      paddingHorizontal: Space.xs,
      paddingTop: Space.xxs,
      paddingBottom: Space.xxs,
      ...shadowRaised(theme), // No border: white on the tinted page, lifted (owner, 2026-12-14).
    },
    inputWrapMath: { borderWidth: 0, borderRadius: 0, backgroundColor: theme.bg, shadowOpacity: 0, elevation: 0 },
    sendStatus: {
      marginTop: Space.xxs, marginLeft: Space.xl + Space.xs,
      ...Type.meta,
      color: theme.textSecondary,
    },
    tooLongNote: { color: theme.danger, marginRight: Space.sm },
    inputRowMain: { flexDirection: "row", alignItems: "flex-end", gap: Space.xxs },
    inputRowMainExpanded: { flex: 1, minHeight: 0 },
    controlsRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
    trailingControls: { flexDirection: "row", alignItems: "center", gap: Space.xs },
    inputField: {
      flex: 1,
      justifyContent: "flex-end",
      minHeight: COMPOSER_CONTROL_SIZE,
      position: "relative",
    },
    inputFieldStacked: { paddingHorizontal: Space.xs }, // text starts where the + glyph does
    inputFieldExpanded: { justifyContent: "flex-start", minHeight: 0, paddingBottom: 0 },
    expandControlRow: {
      minHeight: Space.minTouch,
      flexDirection: "row",
      justifyContent: "flex-end",
      alignItems: "center",
    },
    expandControl: {
      width: Space.minTouch,
      height: Space.minTouch,
      borderRadius: Space.minTouch / 2,
      alignItems: "center",
      justifyContent: "center",
    },
    emptyCaret: {
      position: "absolute",
      left: 0,
      top: 2,
      bottom: 2,
      justifyContent: "center",
      zIndex: 2,
    },
    attachBtn: {
      width: COMPOSER_CONTROL_SIZE,
      height: COMPOSER_CONTROL_SIZE,
      borderRadius: COMPOSER_CONTROL_SIZE / 2,
      // Keep the + as quiet chrome inside the shared composer surface.
      borderWidth: 0,
      borderColor: "transparent",
      backgroundColor: "transparent",
      alignItems: "center",
      justifyContent: "center",
      marginBottom: 0,
    },
    controlDisabled: { opacity: 0.55 },
    input: {
      // No flex: it stretched the box past its line, and typed text sat above the +.
      ...Type.body,
      fontSize: COMPOSER_FONT_SIZE,
      color: theme.text,
      // Fixed line box. A padded field makes iOS draw the caret a line too high, and
      // Android's own inset would move the text off the placeholder (ComposerPlaceholder).
      lineHeight: COMPOSER_INPUT_LINE_HEIGHT,
      maxHeight: COMPOSER_INPUT_MAX_HEIGHT,
      padding: 0,
      minHeight: COMPOSER_INPUT_LINE_HEIGHT,
    },
    inputExpanded: {
      flex: 1,
      height: undefined,
      maxHeight: undefined,
      minHeight: 0,
      textAlignVertical: "top",
    },
    inputParked: {
      position: "absolute",
      width: 1,
      height: 1,
      opacity: 0,
      overflow: "hidden",
      flex: 0,
    },
    sendBtn: {
      width: COMPOSER_CONTROL_SIZE,
      height: COMPOSER_CONTROL_SIZE,
      borderRadius: Radius.full,
      backgroundColor: theme.primary,
      alignItems: "center",
      justifyContent: "center",
    },
    sendBtnSlot: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "flex-end",
      gap: Space.xxs,
      minHeight: COMPOSER_CONTROL_SIZE,
    },
    sendBtnDisabled: { backgroundColor: theme.border },
    scanHint: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      marginBottom: Space.xs,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
      borderRadius: Radius.sm,
      backgroundColor: theme.primaryLight,
    },
    scanHintText: { flex: 1, ...Type.compact, color: theme.text },
    scanHintCta: { ...Type.compact, ...Weight.bold, color: theme.primary },
  });
}
