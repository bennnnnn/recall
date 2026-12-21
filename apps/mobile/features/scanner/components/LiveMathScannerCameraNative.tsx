import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useMemo,
  useRef,
  useState,
} from "react";
import { StyleSheet, View } from "react-native";
import {
  Camera,
  type CameraRef,
  CommonResolutions,
  useCameraDevice,
  useFrameOutput,
  usePhotoOutput,
} from "react-native-vision-camera";
import {
  useTextRecognition,
  type RegionOfInterest,
} from "react-native-vision-camera-mlkit";
import { createSynchronizable, scheduleOnRN } from "react-native-worklets";

import { type ScanRegion, viewRegionToImageRegion } from "@/features/scanner/model/scannerRegion";
import type { ScannerSubject } from "@/lib/scanner/subjects";
import {
  FRESH_READ_PACE,
  LIVE_READ_INTERVAL_MS,
  nextReadPace,
  shouldReadFrame,
} from "@/features/scanner/model/frameThrottle";
import { type LiveReadState, nextLiveRead } from "@/features/scanner/model/liveText";
import { scanPhotoOptions } from "@/features/scanner/model/scanPhoto";

export type LiveScannerDetection = {
  hasText: boolean;
  stable: boolean;
  text: string;
};

export type LiveScannerCameraHandle = {
  /** A full-resolution capture in the cache; the caller deletes it. */
  takePictureAsync: () => Promise<{ uri: string } | null>;
  /** Focus on a point of the view the preview covers (a tap). */
  focusAt: (point: { x: number; y: number }) => void;
};

export type LiveScannerCameraProps = {
  active: boolean;
  torchOn: boolean;
  zoom: number;
  /** The crop frame, as ratios of the view the preview covers. */
  scanRegion: ScanRegion;
  /** The measured size of the view the preview covers. */
  viewSize: Size;
  /** The subject tab: what counts as a problem's text (`hasUsefulScannerText`). */
  subject: ScannerSubject;
  /** Changes whenever the scanner's status starts over; the reading starts over with it. */
  readEpoch: number;
  onReady: () => void;
  onError: (error: Error) => void;
  onDetectionChange: (detection: LiveScannerDetection) => void;
};

type Size = { width: number; height: number };

const FRAME_RESOLUTION = CommonResolutions.VGA_16_9;

/** The app is portrait-only, so an upright frame is the taller way round. */
function uprightSize(width: number, height: number): Size {
  return { width: Math.min(width, height), height: Math.max(width, height) };
}
const MAX_SCANNER_ZOOM = 6;

/**
 * When the camera thread last read a frame (`lastReadAt`: it checks and sets this frame to
 * frame, as VisionCamera's own async runner keeps its busy flag), and how long it waits
 * between reads (`readInterval`, set here and read there):
 * slower once the reading holds still or finds no text, back to full pace when it changes
 * (`nextReadPace`, told each read by `notePace`), and at full pace whenever the scanner
 * starts again (opened, back from a shot or the background).
 */
function useReadPace(readEpoch: number, active: boolean) {
  const lastReadAt = useMemo(() => createSynchronizable(0), []);
  const readInterval = useMemo(() => createSynchronizable(LIVE_READ_INTERVAL_MS), []);
  const paceRef = useRef(FRESH_READ_PACE);
  useEffect(() => {
    paceRef.current = FRESH_READ_PACE;
    readInterval.setBlocking(LIVE_READ_INTERVAL_MS);
  }, [readEpoch, active, readInterval]);
  const notePace = useCallback(
    (hasText: boolean, stable: boolean) => {
      const { pace, intervalMs } = nextReadPace(paceRef.current, { hasText, stable }, Date.now());
      paceRef.current = pace;
      if (intervalMs !== readInterval.getDirty()) readInterval.setBlocking(intervalMs);
    },
    [readInterval],
  );
  return { lastReadAt, readInterval, notePace };
}

/**
 * Native VisionCamera preview + low-resolution ML Kit frame OCR.
 *
 * The live OCR is only a targeting signal. Recall still performs the final,
 * high-quality Mathpix/vision read after capture, so live frames never hit a
 * paid cloud OCR endpoint.
 */
export const LiveMathScannerCameraNative = forwardRef<LiveScannerCameraHandle, LiveScannerCameraProps>(
  function LiveMathScannerCameraNative(
    {
      active,
      torchOn,
      zoom,
      scanRegion,
      viewSize,
      subject,
      readEpoch,
      onReady,
      onError,
      onDetectionChange,
    },
    ref,
  ) {
    const device = useCameraDevice("back");
    const cameraRef = useRef<CameraRef>(null);
    const photoOutput = usePhotoOutput({
      targetResolution: CommonResolutions.UHD_4_3,
      containerFormat: "jpeg",
      quality: 0.92,
      qualityPrioritization: "balanced",
    });
    const [frameSize, setFrameSize] = useState<Size>(() =>
      uprightSize(FRAME_RESOLUTION.width, FRAME_RESOLUTION.height),
    );
    // The preview covers the view, so the frame's hidden overflow is mapped
    // out exactly as the capture crop maps it.
    const roi = useMemo<RegionOfInterest>(
      () => ({
        ...viewRegionToImageRegion(
          scanRegion, frameSize.width, frameSize.height,
          viewSize.width, viewSize.height,
        ),
        unit: "normalized",
      }),
      [frameSize, scanRegion, viewSize.height, viewSize.width],
    );
    const { textRecognition } = useTextRecognition({
      language: "LATIN",
      roi,
      scaleFactor: 0.92,
    });
    const { lastReadAt, readInterval, notePace } = useReadPace(readEpoch, active);
    const readRef = useRef<LiveReadState>({ text: "", count: 0 });
    const lastDetectionKeyRef = useRef("");
    // The scanner's status started over (a moved frame, another subject, a retake): so does
    // the reading, or a steady read would never be published again.
    useEffect(() => {
      readRef.current = { text: "", count: 0 };
      lastDetectionKeyRef.current = "";
    }, [readEpoch]);

    const publishFrameText = useCallback(
      (rawText: string, frameWidth: number, frameHeight: number) => {
        if (!active) return;
        const upright = uprightSize(frameWidth, frameHeight);
        setFrameSize((current) =>
          current.width === upright.width && current.height === upright.height ? current : upright,
        );
        const { state, hasText, stable } = nextLiveRead(readRef.current, rawText, subject);
        readRef.current = state;
        notePace(hasText, stable);
        const key = `${hasText ? 1 : 0}:${stable ? 1 : 0}`;
        if (key === lastDetectionKeyRef.current) return;
        lastDetectionKeyRef.current = key;
        onDetectionChange({ hasText, stable, text: rawText.trim() });
      },
      [active, notePace, onDetectionChange, subject],
    );

    const frameOutput = useFrameOutput({
      targetResolution: FRAME_RESOLUTION,
      pixelFormat: "yuv",
      dropFramesWhileBusy: true,
      onFrameDropped: () => undefined,
      onFrame(frame) {
        "worklet";
        try {
          if (!active) return;
          const now = Date.now();
          if (!shouldReadFrame(lastReadAt.getDirty(), now, readInterval.getDirty())) return;
          lastReadAt.setBlocking(now);
          const result = textRecognition(frame, { outputOrientation: "portrait" });
          scheduleOnRN(publishFrameText, result.text, frame.width, frame.height);
        } finally {
          frame.dispose();
        }
      },
    });

    const outputs = useMemo(() => [photoOutput, frameOutput], [frameOutput, photoOutput]);
    const constraints = useMemo(() => [{ fps: 30 }], []);

    const cameraZoom = useMemo(() => {
      if (!device) return 1;
      const neutral = Math.min(device.maxZoom, Math.max(device.minZoom, 1));
      const max = Math.max(neutral, Math.min(device.maxZoom, MAX_SCANNER_ZOOM));
      return neutral + Math.min(1, Math.max(0, zoom)) * (max - neutral);
    }, [device, zoom]);

    useImperativeHandle(
      ref,
      () => ({
        async takePictureAsync() {
          if (!device || !active) return null;
          const photo = await photoOutput.capturePhotoToFile(
            scanPhotoOptions(device.supportsDistortionCorrection),
            {},
          );
          return {
            uri: `file://${photo.filePath}`,
          };
        },
        focusAt(point) {
          // A camera that cannot focus there (or is not started) keeps its own focus.
          void cameraRef.current?.focusTo(point)
            .catch((error: unknown) => console.warn("[scanner] focus failed", error instanceof Error ? error.message : typeof error));
        },
      }),
      [active, device, photoOutput],
    );

    if (!device) {
      return <View style={StyleSheet.absoluteFill} />;
    }

    return (
      <Camera
        ref={cameraRef}
        style={StyleSheet.absoluteFill}
        device={device}
        isActive={active}
        outputs={outputs}
        constraints={constraints}
        orientationSource="interface"
        zoom={cameraZoom}
        torchMode={active && torchOn && device.hasTorch ? "on" : "off"}
        enableSmoothAutoFocus
        onStarted={onReady}
        onError={onError}
      />
    );
  },
);
