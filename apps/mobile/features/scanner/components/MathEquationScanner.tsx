import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  type LayoutChangeEvent,
  Platform,
  StyleSheet,
  View,
  useWindowDimensions,
} from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { StatusBar } from "expo-status-bar";
import { useLightStatusBarFirst } from "@/ui/hooks/useLightStatusBarFirst";
import { useWindowInsets } from "@/ui/hooks/useWindowInsets";
import { useTranslation } from "react-i18next";

import { MathScannerChrome } from "@/features/scanner/components/MathScannerChrome";
import { MathScannerCropOverlay } from "@/features/scanner/components/MathScannerCropOverlay";
import { LiveMathScannerCamera } from "@/features/scanner/components/LiveMathScannerCamera";
import { ScannerCameraUnavailable } from "@/features/scanner/components/ScannerCameraUnavailable";
import { ScannerFocusArea, ScannerFocusRing } from "@/features/scanner/components/ScannerFocusRing";
import { ScannerPermission } from "@/features/scanner/components/ScannerPermission";
import { ScannerPreviewImage } from "@/features/scanner/components/ScannerPreviewImage";
import { useAutoCapture } from "@/features/scanner/hooks/useAutoCapture";
import { useLiveScanStatus } from "@/features/scanner/hooks/useLiveScanStatus";
import { useMathScannerCrop } from "@/features/scanner/hooks/useMathScannerCrop";
import { useScanContentFit } from "@/features/scanner/hooks/useScanContentFit";
import { useScannerCameraPermission } from "@/features/scanner/hooks/useScannerCameraPermission";
import { useScannerCamera } from "@/features/scanner/hooks/useScannerCamera";
import { useScannerImageInput, type ShotFile } from "@/features/scanner/hooks/useScannerImageInput";
import { useScannerFocus } from "@/features/scanner/hooks/useScannerFocus";
import { useAppActive } from "@/hooks/useAppActive";
import { useLiveFrame } from "@/features/scanner/hooks/useLiveFrame";
import type { ImageBox } from "@/features/scanner/model/contentFit";
import type { PendingAttachment } from "@/features/attachments/model/attachments";
import { selection } from "@/lib/haptics";
import { useReduceMotion } from "@/lib/theme/motion";
import {
  containedPhotoRegion,
  defaultScanRegion,
  regionsClose,
  scanChromeInset,
  type ScanRegion,
} from "@/features/scanner/model/scannerRegion";
import {
  cropScanImage,
  measureScanImage,
  ScanFiles,
  solveCut,
  type ShotSource,
} from "@/features/scanner/model/scanImage";
import {
  playScannerSwitchCue,
  useScannerSwitchCue,
} from "@/features/scanner/model/switchCue";
import { isSolveSubject, SCANNER_SUBJECTS, type ScannerSubject } from "@/lib/scanner/subjects";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme } from "@/lib/theme/colors";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

type Props = {
  visible: boolean;
  onClose: () => void;
  /**
   * Hand the cropped photo to the chat with its subject: a solving tab's is sent and the
   * turn reads and solves it; Other's waits in the composer. The composer then owns the file.
   */
  onCaptured: (pending: PendingAttachment, subject: ScannerSubject) => void;
};

/** A still's measured size, captured subject and live-frame position on the crop screen. */
type ScanShot = PendingAttachment & {
  width: number;
  height: number;
  subject: ScannerSubject;
  aim?: ImageBox | null;
  /** A camera shot's original photo, which Send cuts the crop from (`cropInSource`). */
  source?: ShotSource | null;
};

const ANDROID_DISMISS_MS = 400;

type ShotSetters = {
  setBusy: (busy: boolean) => void;
  setCapturing: (capturing: boolean) => void;
  setError: (error: string | null) => void;
};

/**
 * One shot's work at a time (a capture or a preview Send, never two), told whether the
 * scanner is still the session it started in; when it ends the shutter is free again.
 */
function useShotRunner(sessionRef: { current: number }, setters: ShotSetters, t: (key: string) => string) {
  const pendingRef = useRef(false);
  const { setBusy, setCapturing, setError } = setters;
  return useCallback(async (work: (isCurrent: () => boolean) => Promise<void>) => {
    if (pendingRef.current) return;
    pendingRef.current = true;
    const session = sessionRef.current;
    const isCurrent = () => session === sessionRef.current;
    try {
      await work(isCurrent);
    } catch {
      if (isCurrent()) setError(t("chat.math_scan_failed"));
    } finally {
      pendingRef.current = false;
      setBusy(false);
      setCapturing(false);
    }
  }, [sessionRef, setBusy, setCapturing, setError, t]);
}

/**
 * Keep the crop frame live over the camera so the student aims before capture; a tap
 * focuses there. A camera shot is cut to that live region with room around it and shown
 * as a still with its own adjustable crop, opening on the live frame, as an imported
 * photo is; once the phone has read the still's text the frame moves onto it
 * (`useScanContentFit`). Nothing is sent until Send. Send sends the crop to the chat
 * with the subject, and the turn reads and solves it; on the General tab the button is Ask,
 * and the crop goes into the composer for the student to write what to ask.
 *
 * On a solving tab a problem the live reader holds steady is taken by itself, the shutter's
 * ring turning first (`useAutoCapture`); the same problem is not taken again after Retake.
 *
 * Capture is never a silent tap: while the camera starts the shutter says so, and
 * a camera that cannot run says why in the viewfinder and offers a photo instead.
 *
 * A shot checks after every await that the scanner is still in the session it
 * started in: one that lands after close is dropped and its files deleted.
 */
export function MathEquationScanner({ visible, onClose, onCaptured }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const insets = useWindowInsets();
  const windowSize = useWindowDimensions();
  // The camera fills this view; the overlay and the crop map against its measured size.
  const [view, setView] = useState({ width: windowSize.width, height: windowSize.height });
  const handleLayout = useCallback((event: LayoutChangeEvent) => {
    const { width, height } = event.nativeEvent.layout;
    if (!(width > 0 && height > 0)) return;
    setView((current) =>
      current.width === width && current.height === height ? current : { width, height },
    );
  }, []);
  const s = useMemo(() => makeStyles(theme), [theme]);
  const reduceMotion = useReduceMotion();
  const modalVisible = useLightStatusBarFirst(visible);
  const [permission, requestPermission] = useScannerCameraPermission(visible);
  const granted = Boolean(permission?.granted);
  const [hosted, setHosted] = useState(visible);
  const [busy, setBusy] = useState(false);
  const [capturing, setCapturing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ScanShot | null>(null);
  const [torchOn, setTorchOn] = useState(false);
  const [subject, setSubject] = useState<ScannerSubject>("math");
  const [files] = useState(() => new ScanFiles());
  const live = useAppActive() && granted && visible && !preview && (!busy || capturing);
  const camera = useScannerCamera({ live });
  const { cameraRef, resetCamera } = camera;
  const cameraStatus = camera.status;
  // Bumped on every open and close; work started in an older session is stale.
  const sessionRef = useRef(0);
  const [zoom, setZoom] = useState(0);
  const [liveRegion, setLiveRegion] = useState<ScanRegion | null>(null);
  const { liveStatus, steadyText, readEpoch, resetLive, handleLiveDetection } = useLiveScanStatus();
  const inset = useMemo(
    () => scanChromeInset(view.width, view.height, { top: insets.top, bottom: insets.bottom }),
    [view.width, view.height, insets.top, insets.bottom],
  );
  const handleRegionChange = useCallback((region: ScanRegion) => {
    setLiveRegion((current) => (current && regionsClose(current, region) ? current : region));
    resetLive();
  }, [resetLive]);
  const focus = useScannerFocus(cameraRef, live && cameraStatus.kind === "ready", inset.top * view.height);
  const crop = useMathScannerCrop({
    windowWidth: view.width,
    windowHeight: view.height,
    inset,
    preview: Boolean(preview),
    reduceMotion,
    onZoom: setZoom,
    onRegionChange: handleRegionChange,
    onTap: focus.focusAt,
  });
  const liveFrame = useLiveFrame(crop);
  const scanRegion = liveRegion ?? defaultScanRegion(inset);

  const previewFrame = useMemo(
    () => preview
      ? containedPhotoRegion(preview.width, preview.height, view.width, view.height, inset)
      : null,
    [inset, preview, view.height, view.width],
  );
  useScanContentFit({ preview, previewFrame, crop });
  useEffect(() => { if (!live) resetLive(); }, [live, resetLive]);

  useEffect(() => {
    sessionRef.current += 1;
    if (visible) {
      setHosted(true);
      setPreview(null);
      setError(null);
      setTorchOn(false);
      resetCamera();
      resetLive();
      liveFrame.reset();
      crop.resetZoom();
      return;
    }
    files.discardAll();
    if (Platform.OS === "ios") return;
    const timer = setTimeout(() => setHosted(false), ANDROID_DISMISS_MS);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- open-only reset: the crop helpers are stable enough per open
  }, [visible]);

  useEffect(() => () => {
    sessionRef.current += 1;
    files.discardAll();
  }, [files]);
  useScannerSwitchCue(visible);

  /** Show a shot for a manual crop, sized in the space the crop is cut in; `aim` is the live frame in it. */
  const showShot = useCallback(
    async (pending: ShotFile, shotSubject: ScannerSubject, isCurrent: () => boolean, aim: ImageBox | null = null) => {
      try {
        const size = await measureScanImage(pending.localUri);
        if (isCurrent()) setPreview({ ...pending, ...size, subject: shotSubject, aim });
        else files.discard(pending.localUri);
      } catch {
        files.discard(pending.localUri);
        if (isCurrent()) setError(t("chat.math_scan_failed"));
      }
    },
    [files, t],
  );

  const runShot = useShotRunner(sessionRef, { setBusy, setCapturing, setError }, t);

  /** Send a fresh crop, unless the scanner closed while it was cut. It becomes the chat's file. */
  const deliverCrop = useCallback(
    (cropped: PendingAttachment, shotSubject: ScannerSubject, isCurrent: () => boolean) => {
      files.track(cropped.localUri);
      if (!isCurrent()) {
        files.discard(cropped.localUri);
        return;
      }
      files.handOff(cropped.localUri);
      files.discardAll();
      resetLive();
      onCaptured(cropped, shotSubject);
    },
    [files, onCaptured, resetLive],
  );

  const { capture, openPicker } = useScannerImageInput({
    busy, preview: Boolean(preview), camera, crop, liveFrame, view, subject, files, sessionRef,
    runShot, showShot, resetLive, setBusy, setCapturing, setError, t,
  });

  // A problem held steady in the frame on a solving tab is taken by itself; Other waits for the
  // shutter, since any page there may be the one. Nothing is sent before Send either way.
  const autoCapture = useAutoCapture({
    enabled: live && !busy && cameraStatus.kind === "ready" && isSolveSubject(subject),
    steadyText, held: crop.gestureActive, capture,
    resetKey: `${visible ? "open" : "closed"}:${subject}`,
  });

  const confirmPreview = useCallback(() => {
    if (!preview || busy || !previewFrame) return;
    const shotSubject = preview.subject;
    const region = crop.readRegion();
    void runShot(async (isCurrent) => {
      setBusy(true);
      setError(null);
      const cut = solveCut(preview, region, previewFrame);
      const cropped = await cropScanImage(cut.uri, cut.cropFor, ...(cut.maxEdge === undefined ? [] : [cut.maxEdge]));
      deliverCrop(
        { localUri: cropped.uri, contentType: "image/jpeg", fileName: preview.fileName, kind: "image" },
        shotSubject,
        isCurrent,
      );
    });
  }, [busy, crop, deliverCrop, preview, previewFrame, runShot]);

  /** Back to the live camera, by Retake or Android Back (held while Send cuts the shot); the last shot's files are deleted. */
  const retake = useCallback(() => {
    if (busy) return;
    files.discardAll();
    resetLive();
    liveFrame.reset();
    setPreview(null);
    setError(null);
  }, [busy, files, liveFrame, resetLive]);

  const changeSubject = useCallback((next: ScannerSubject) => {
    if (next === subject) return;
    const currentIndex = SCANNER_SUBJECTS.indexOf(next);
    const previousIndex = SCANNER_SUBJECTS.indexOf(subject);
    selection();
    void playScannerSwitchCue(currentIndex > previousIndex ? 1 : -1);
    resetLive();
    setSubject(next);
  }, [resetLive, subject]);


  const cameraOff = cameraStatus.kind === "unavailable";

  if (!hosted && !visible) return null;

  const modal = (
    <FullScreenModal
      visible={modalVisible}
      animationType="fade"
      presentationStyle="fullScreen"
      statusBarTranslucent
      onRequestClose={preview ? retake : onClose}
      onDismiss={() => setHosted(false)}
      testID="math-scanner-modal"
    >
      <GestureHandlerRootView style={s.root} onLayout={handleLayout}>
        {!permission && !preview ? (
          <View style={s.center}>
            <ActivityIndicator color={theme.onMedia} />
          </View>
        ) : !granted && !preview ? (
          <ScannerPermission
            permission={permission}
            requestPermission={() => void requestPermission()}
          />
        ) : (
          <View style={StyleSheet.absoluteFill} collapsable={false}>
            {granted ? <View style={StyleSheet.absoluteFill} testID="math-scanner-camera" pointerEvents="none">
              <LiveMathScannerCamera
                ref={cameraRef}
                active={live}
                torchOn={live && torchOn && camera.cameraStarted}
                zoom={zoom}
                scanRegion={scanRegion}
                viewSize={view}
                subject={subject}
                readEpoch={readEpoch}
                onReady={camera.onReady}
                onError={camera.onError}
                onUnavailable={camera.onUnavailable}
                onDetectionChange={handleLiveDetection}
              />
            </View> : null}
            {granted && !preview && cameraStatus.kind === "ready" ? (
              <ScannerFocusArea gesture={focus.tapGesture} inset={inset} viewHeight={view.height} />
            ) : null}
            {preview ? <ScannerPreviewImage uri={preview.localUri} frame={previewFrame} view={view} /> : null}
            {preview || (granted && !cameraOff) ? (
              <MathScannerCropOverlay
                regionGesture={crop.regionGesture}
                handles={crop.handles}
                regionStyle={crop.regionStyle}
                maskTopStyle={crop.maskTopStyle}
                maskBottomStyle={crop.maskBottomStyle}
                maskLeftStyle={crop.maskLeftStyle}
                maskRightStyle={crop.maskRightStyle}
                liveStatus={preview ? "idle" : liveStatus}
                onGrow={crop.growRegion}
                onShrink={crop.shrinkRegion}
              />
            ) : null}
            <ScannerFocusRing point={focus.focusPoint} />
          </View>
        )}
        <MathScannerChrome
          insets={insets}
          granted={granted}
          preview={Boolean(preview)}
          busy={busy}
          capturing={capturing || autoCapture.counting}
          camera={cameraStatus.kind}
          fallback={granted && !preview && cameraStatus.kind === "unavailable" ? (
            <ScannerCameraUnavailable
              reason={cameraStatus.reason}
              busy={busy}
              onTakePhoto={() => void openPicker("camera")}
            />
          ) : null}
          torchOn={torchOn}
          subject={preview?.subject ?? subject}
          error={error}
          onClose={onClose}
          onSubjectChange={changeSubject}
          onToggleTorch={() => {
            selection();
            setTorchOn((on) => !on);
          }}
          onOpenPhotos={() => void openPicker("photos")}
          onOpenFiles={() => void openPicker("files")}
          onCapture={autoCapture.shoot}
          onRetake={retake}
          onSend={confirmPreview}
        />
      </GestureHandlerRootView>
    </FullScreenModal>
  );
  return (
    <>
      {visible ? <StatusBar style="light" /> : null}
      {modal}
    </>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    root: {
      flex: 1,
      backgroundColor: theme.mediaScrim,
    },
    center: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      paddingHorizontal: Space.xl,
      gap: Space.md,
    },
  });
}
