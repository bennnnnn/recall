import { StyleSheet } from "react-native";

import {
  COMPOSER_CONTROL_SIZE,
  COMPOSER_FONT_SIZE,
  COMPOSER_INPUT_LINE_HEIGHT,
  COMPOSER_INPUT_MAX_HEIGHT,
} from "@/features/chat/model/composerLogic";
import { Layer } from "@/lib/theme/layer";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";

const COMPOSER_VERTICAL_PADDING = 6;
/**
 * Attachments and the row (+, field, buttons) share one white card, flat: no shadow, and an edge
 * in the page's color that parts it from the thread behind (owner, 2026-12-24). Its padding gives
 * the edge's width back, so nothing moves.
 */
const CARD_EDGE = 1;

/**
 * Takes the height left, and gives it up: `flex: 1` alone does not shrink once Yoga has sized it
 * by its content, so a long draft the math page opened with pushed the keyboard's last row off a
 * small screen.
 */
const FILLS = { flexGrow: 1, flexShrink: 1, flexBasis: 0, minHeight: 0 } as const;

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
    expandedFill: FILLS,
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
      backgroundColor: theme.composerBg,
      borderRadius: Radius.composer,
      borderWidth: CARD_EDGE,
      borderColor: theme.bg,
      paddingHorizontal: Space.xs - CARD_EDGE,
      paddingVertical: Space.xxs - CARD_EDGE,
    },
    inputWrapMath: { borderRadius: 0, backgroundColor: theme.bg },
    sendStatus: {
      marginTop: Space.xxs, marginLeft: Space.xl + Space.xs,
      ...Type.meta,
      color: theme.textSecondary,
    },
    tooLongNote: { color: theme.danger, marginRight: Space.sm },
    inputRowMain: { flexDirection: "row", alignItems: "flex-end", gap: Space.xxs },
    inputRowMainExpanded: FILLS,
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
