/* eslint-disable react-hooks/immutability -- Reanimated shared values are mutated on the UI thread by design */
import { type ReactNode, useCallback, useMemo, useState } from "react";
import {
  ActivityIndicator,
  type LayoutChangeEvent,
  Pressable,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { Pressable as GHPressable } from "react-native-gesture-handler";
import Animated, {
  useAnimatedStyle,
  useSharedValue,
  withTiming,
} from "react-native-reanimated";
import type { EdgeInsets } from "react-native-safe-area-context";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { ShutterProgressRing } from "@/features/scanner/components/ShutterProgressRing";
import { ShutterSubjectDisc } from "@/features/scanner/components/ScannerSubjectMark";
import { ScannerSubjectSwitcher } from "@/features/scanner/components/ScannerSubjectSwitcher";
import { IconSize } from "@/ui/icons/sizes";
import {
  SCANNER_SHUTTER_PX,
  SCANNER_SUBJECT_SWITCHER_PX,
  SCANNER_TOP_CONTROL_PX,
} from "@/features/scanner/model/scannerRegion";
import { Motion, motionMs, useReduceMotion } from "@/lib/theme/motion";
import { Radius } from "@/lib/theme/radius";
import type { ScannerCameraStatus } from "@/features/scanner/model/cameraStatus";
import { isSolveSubject, type ScannerSubject } from "@/lib/scanner/subjects";
import { Space } from "@/lib/theme/space";
import { darkTheme, Theme, useTheme, withAlpha } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

/** The glassy side controls' disc, and the slot each sits in beside the shutter. */
const SIDE_CONTROL_PX = 52;
const SIDE_SLOT_PX = 72;

type Props = {
  insets: EdgeInsets;
  granted: boolean;
  preview: boolean;
  busy: boolean;
  /** Capture is in flight. Library picks stay off this so the shutter does not spin. */
  capturing?: boolean;
  /**
   * The live camera: Capture works once it is `ready`. While it is `starting` the shutter
   * is dimmed with a spinner; `unavailable` dims it, and the viewfinder says why.
   */
  camera?: ScannerCameraStatus["kind"];
  fallback?: ReactNode;
  torchOn: boolean;
  subject: ScannerSubject;
  error: string | null;
  onClose: () => void;
  onSubjectChange: (subject: ScannerSubject) => void;
  onToggleTorch: () => void;
  /** Tap: the Photos picker. Long press (or the screen-reader action): the Files picker. */
  onOpenPhotos: () => void;
  onOpenFiles: () => void;
  onCapture: () => void;
  onRetake: () => void;
  /** The preview's primary button: Send sends the crop, or for General, Ask attaches it. */
  onSend: () => void;
};

export function MathScannerChrome({
  insets,
  granted,
  preview,
  busy,
  capturing = false,
  camera = "ready",
  fallback,
  torchOn,
  subject,
  error,
  onClose,
  onSubjectChange,
  onToggleTorch,
  onOpenPhotos,
  onOpenFiles,
  onCapture,
  onRetake,
  onSend,
}: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const reduceMotion = useReduceMotion();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const shutterScale = useSharedValue(1);
  const pressMs = motionMs(Motion.duration.press, reduceMotion);

  const shutterStyle = useAnimatedStyle(() => ({
    transform: [{ scale: shutterScale.value }],
  }));

  const solves = isSolveSubject(subject);
  const cameraReady = camera === "ready";
  const cameraStarting = camera === "starting";
  const cameraOff = camera === "unavailable";
  const bottomPad = Math.max(insets.bottom, Space.md) + Space.sm;
  const errorBanner = useErrorBannerBottom(bottomPad);
  useLiveAnnouncement(error);

  const closeButton = (
    <Pressable
      style={s.topBtn}
      onPress={onClose}
      hitSlop={20}
      testID="math-scanner-close"
      accessibilityRole="button"
      accessibilityLabel={t("common.close")}
    >
      <View style={s.topGlass} pointerEvents="none" />
      <Icon name="close" size={IconSize.md} color={theme.onMedia} />
    </Pressable>
  );

  return (
    <View style={s.root} pointerEvents="box-none">
      {fallback ? (
        <View
          testID="math-scanner-fallback"
          style={[s.fallback, {
            paddingTop: insets.top + SCANNER_TOP_CONTROL_PX + Space.md,
            paddingBottom: errorBanner.bottom,
          }]}
        >
          {fallback}
        </View>
      ) : null}
      {!preview ? (
        <View style={[s.topBar, { paddingTop: insets.top + Space.xs }]}>{closeButton}</View>
      ) : null}

      {error ? (
        <View style={[s.error, { bottom: errorBanner.bottom }]} testID="math-scanner-error">
          <Icon
            name="alert-circle"
            size={IconSize.sm}
            color={theme.onMedia}
            testID="math-scanner-error-icon"
          />
          <Text style={s.errorText} accessibilityLiveRegion="polite" accessibilityRole="alert">
            {error}
          </Text>
        </View>
      ) : null}

      {preview ? (
        <PreviewActions subject={subject} busy={busy} bottomPad={bottomPad} onRetake={onRetake} onSend={onSend} />
      ) : granted ? (
        <View style={[s.bottom, { paddingBottom: bottomPad }]} onLayout={errorBanner.onControlsLayout} testID="math-scanner-controls">
          {fallback ? null : <View style={s.bottomScrim} pointerEvents="none" />}
          <ScannerSubjectSwitcher value={subject} onChange={onSubjectChange} />
          <View style={s.controls}>
            <GHPressable
              style={[s.sideControl, s.photosControl, busy ? s.dimmed : null]}
              onPress={onOpenPhotos}
              onLongPress={onOpenFiles}
              disabled={busy}
              testID="math-scanner-photos"
              accessibilityRole="button"
              accessibilityState={{ disabled: busy }}
              accessibilityLabel={t("chat.math_scan_photos_a11y")}
              accessibilityHint={t("chat.math_scan_files_hint")}
              accessibilityActions={[{ name: "files", label: t("chat.math_scan_files_a11y") }]}
              onAccessibilityAction={(event) => {
                if (event.nativeEvent.actionName === "files") onOpenFiles();
              }}
            >
              <Icon name="image" size={IconSize.md} color={theme.onMedia} />
            </GHPressable>
            <GHPressable
              onPressIn={() => {
                shutterScale.value = withTiming(0.92, { duration: pressMs });
              }}
              onPressOut={() => {
                shutterScale.value = withTiming(1, { duration: pressMs });
              }}
              onPress={onCapture}
              disabled={busy || !cameraReady}
              testID="math-scanner-shutter"
              accessibilityRole="button"
              accessibilityState={{ disabled: busy || !cameraReady, busy: busy || cameraStarting }}
              accessibilityLabel={solves ? t("chat.math_scan_capture_a11y") : t("chat.math_scan_capture_photo_a11y")}
              accessibilityHint={cameraStarting ? t("chat.math_scan_camera_starting") : undefined}
            >
              <Animated.View
                style={[s.shutter, shutterStyle, cameraReady ? null : s.dimmed]}
                testID={`math-scanner-shutter-${camera}`}
              >
                {/* The mark shows from the first frame; a shot in flight turns the rim around it. */}
                <ShutterSubjectDisc subject={subject} />{capturing ? <ShutterProgressRing /> : null}
              </Animated.View>
            </GHPressable>
            <View style={s.sideSlot}>
              <GHPressable
                style={[s.sideControl, torchOn ? s.torchOn : null, cameraOff ? s.dimmed : null]}
                onPress={onToggleTorch}
                disabled={busy || cameraOff}
                testID="math-scanner-torch"
                accessibilityRole="button"
                accessibilityState={{ selected: torchOn, disabled: busy || cameraOff }}
                accessibilityLabel={
                  torchOn ? t("chat.math_scan_torch_on_a11y") : t("chat.math_scan_torch_off_a11y")
                }
              >
                <Icon
                  name="flashlight"
                  size={IconSize.md}
                  color={torchOn ? theme.mediaScrim : theme.onMedia}
                />
              </GHPressable>
            </View>
          </View>
        </View>
      ) : null}
    </View>
  );
}

type PreviewActionsProps = {
  subject: ScannerSubject;
  busy: boolean;
  bottomPad: number;
  onRetake: () => void;
  onSend: () => void;
};

/** The crop screen's Retake, and Send: on General it reads Ask, and puts the crop in the composer. */
function PreviewActions({ subject, busy, bottomPad, onRetake, onSend }: PreviewActionsProps) {
  const { t } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const solves = isSolveSubject(subject);
  const primaryLabel = solves ? t("chat.math_scan_send") : t("chat.math_scan_ask");
  return (
    <View style={[s.previewActions, { paddingBottom: bottomPad }]}>
      <GHPressable
        style={s.previewSecondary}
        onPress={onRetake}
        disabled={busy}
        accessibilityRole="button"
        accessibilityState={{ disabled: busy }}
        testID="math-scanner-preview-retake"
        accessibilityLabel={t("chat.math_scan_retake")}
      >
        <Text style={s.previewSecondaryText}>{t("chat.math_scan_retake")}</Text>
      </GHPressable>
      <GHPressable
        style={s.previewPrimary}
        onPress={onSend}
        disabled={busy}
        accessibilityRole="button"
        accessibilityState={{ disabled: busy, busy }}
        testID="math-scanner-preview-send"
        accessibilityLabel={primaryLabel}
        accessibilityHint={solves ? undefined : t("chat.math_scan_ask_hint")}
      >
        {busy ? (
          <ActivityIndicator color={theme.onPrimary} />
        ) : (
          <Text style={s.previewPrimaryText}>{primaryLabel}</Text>
        )}
      </GHPressable>
    </View>
  );
}

/**
 * Where the error banner sits: above the shutter and the subject tabs. The tabs grow with the
 * reader's text size, so once the controls are measured the banner clears them as drawn.
 */
function useErrorBannerBottom(bottomPad: number) {
  const [controlsHeight, setControlsHeight] = useState(0);
  const onControlsLayout = useCallback((event: LayoutChangeEvent) => {
    const height = Math.ceil(event.nativeEvent.layout.height);
    setControlsHeight((current) => (current === height ? current : height));
  }, []);
  const atDefaultSize = bottomPad + SCANNER_SHUTTER_PX + SCANNER_SUBJECT_SWITCHER_PX + Space.xl;
  return { bottom: Math.max(atDefaultSize, controlsHeight + Space.sm), onControlsLayout };
}

/** The see-through disc of the X, the photo button and the torch. */
function glass(theme: Theme) {
  return {
    backgroundColor: withAlpha(theme.onMedia, 0.14),
    borderWidth: StyleSheet.hairlineWidth,
    borderColor: withAlpha(theme.onMedia, 0.24),
  };
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    root: {
      ...StyleSheet.absoluteFill,
      zIndex: 40,
    },
    fallback: { ...StyleSheet.absoluteFill, backgroundColor: darkTheme.elevated },
    topBar: {
      position: "absolute",
      top: 0,
      left: Space.md,
      right: Space.md,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "flex-start",
      zIndex: 50,
    },
    topBtn: {
      width: SCANNER_TOP_CONTROL_PX,
      height: SCANNER_TOP_CONTROL_PX,
      borderRadius: Radius.full,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: withAlpha(theme.mediaScrim, 0.55),
    },
    // The photo button's glass, over the scrim: the disc shows on black, the X on white paper.
    topGlass: {
      ...StyleSheet.absoluteFill,
      borderRadius: Radius.full,
      ...glass(theme),
    },
    // Lit: the selected subject tab's look, white with dark ink.
    torchOn: { backgroundColor: theme.onMedia },
    // White ink and an icon: red on this scrim over a white page read 1.45:1.
    error: {
      position: "absolute",
      left: Space.md,
      right: Space.md,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: Space.xs,
      backgroundColor: withAlpha(theme.mediaScrim, 0.65),
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
      borderRadius: Radius.xs,
      zIndex: 10,
    },
    errorText: {
      ...Type.compact,
      flexShrink: 1,
      color: theme.onMedia,
      textAlign: "center",
    },
    bottom: {
      position: "absolute",
      left: 0,
      right: 0,
      bottom: 0,
      zIndex: 10,
    },
    bottomScrim: {
      ...StyleSheet.absoluteFill,
      backgroundColor: withAlpha(theme.mediaScrim, 0.45),
    },
    controls: {
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "space-between",
      paddingHorizontal: Space.md,
      marginTop: Space.sm,
    },
    sideControl: {
      width: SIDE_CONTROL_PX,
      height: SIDE_CONTROL_PX,
      borderRadius: Radius.full,
      alignItems: "center",
      justifyContent: "center",
      ...glass(theme),
    },
    // The torch's glassy disc, centred in the torch's 72 pt slot on the other side.
    photosControl: {
      marginHorizontal: (SIDE_SLOT_PX - SIDE_CONTROL_PX) / 2,
    },
    sideSlot: {
      width: SIDE_SLOT_PX,
      height: SIDE_CONTROL_PX,
      alignItems: "center",
      justifyContent: "center",
    },
    shutter: {
      width: SCANNER_SHUTTER_PX,
      height: SCANNER_SHUTTER_PX,
      borderRadius: Radius.full,
      borderWidth: 4,
      borderColor: theme.onMedia,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: withAlpha(theme.onMedia, 0.18),
    },
    // Not ready yet, or no camera: visibly not a button that takes a photo now.
    dimmed: {
      opacity: 0.4,
    },
    previewActions: {
      position: "absolute",
      left: Space.md,
      right: Space.md,
      bottom: 0,
      flexDirection: "row",
      gap: Space.sm,
      zIndex: 10,
    },
    previewSecondary: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      paddingVertical: Space.sm,
      borderRadius: Radius.md,
      backgroundColor: withAlpha(theme.onMedia, 0.18),
      minHeight: Space.minTouch,
    },
    previewSecondaryText: {
      ...Type.label,
      color: theme.onMedia,
      ...Weight.bold,
    },
    previewPrimary: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      paddingVertical: Space.sm,
      borderRadius: Radius.md,
      backgroundColor: theme.primary,
      minHeight: Space.minTouch,
    },
    previewPrimaryText: {
      ...Type.label,
      color: theme.onPrimary,
      ...Weight.bold,
    },
  });
}
