import { useCallback, type MutableRefObject } from "react";

import type { useLiveFrame } from "@/features/scanner/hooks/useLiveFrame";
import type { useMathScannerCrop } from "@/features/scanner/hooks/useMathScannerCrop";
import type { useScannerCamera } from "@/features/scanner/hooks/useScannerCamera";
import { boxIn, shotCrop, shotCutMaxEdge, type ImageBox } from "@/features/scanner/model/contentFit";
import { cropScanImage, SCAN_MAX_EDGE, type ScanFiles, type ShotSource } from "@/features/scanner/model/scanImage";
import { regionToImageCrop } from "@/features/scanner/model/scannerRegion";
import {
  NativePickerBusyError, NativePickerTimeoutError, pickFromPhotoLibrary, pickImageDocument, takeSystemPhoto,
  type PendingAttachment,
} from "@/features/attachments/model/attachments";
import { impactMedium } from "@/lib/haptics";
import { isSolveSubject, type ScannerSubject } from "@/lib/scanner/subjects";
import { scheduleIdlePromise } from "@/lib/scheduleIdle";

type Options = {
  busy: boolean;
  preview: boolean;
  camera: ReturnType<typeof useScannerCamera>;
  crop: Pick<ReturnType<typeof useMathScannerCrop>, "readRegion">;
  liveFrame: Pick<ReturnType<typeof useLiveFrame>, "moved">;
  view: { width: number; height: number };
  subject: ScannerSubject;
  files: ScanFiles;
  sessionRef: MutableRefObject<number>;
  runShot: (work: (isCurrent: () => boolean) => Promise<void>) => Promise<void>;
  showShot: (pending: ShotFile, subject: ScannerSubject, isCurrent: () => boolean, aim?: ImageBox | null) => Promise<void>;
  resetLive: () => void;
  setBusy: (busy: boolean) => void;
  setCapturing: (capturing: boolean) => void;
  setError: (message: string | null) => void;
  t: (key: string) => string;
};

/** A shot's file, and for a camera shot's cut the photo it was cut from. */
export type ShotFile = PendingAttachment & { source?: ShotSource | null };

/** A camera shot's cut, carrying the photo Send cuts the crop from (`cropInSource`). */
function shotFile(pending: PendingAttachment, cutUri: string, photoUri: string, cut?: ShotSource["cut"]): ShotFile {
  return { ...pending, localUri: cutUri, source: cut ? { uri: photoUri, cut } : null };
}

type ShotCut = ShotSource["cut"];
/** Where a camera shot's live frame lies: in the whole photo, in its cut (`aim`), and the cut. */
type ShotFraming = { inPhoto?: ImageBox; inCut?: ImageBox; cut?: ShotCut };

/**
 * A camera shot's cut, recorded in `framed`: the live `frame` with room around it (`shotCrop`).
 * Other, its frame untouched, gives no frame: any page (a textbook page, notes, a map) keeps the
 * whole photo, with no aim, so the crop screen opens on all of it. A frame moved on General decides.
 */
function cutShot(framed: ShotFraming, size: { width: number; height: number }, frame: ShotCut | null): ShotCut {
  if (!frame) return (framed.cut = { originX: 0, originY: 0, width: size.width, height: size.height });
  const shot = shotCrop(frame, size);
  framed.inPhoto = boxIn(frame, size);
  framed.inCut = shot.aim;
  framed.cut = shot.crop;
  return shot.crop;
}

/** Captures or imports a scanner image, preserving its subject, live frame and file ownership. */
export function useScannerImageInput({
  busy, preview, camera, crop, liveFrame, view, subject, files, sessionRef,
  runShot, showShot, resetLive, setBusy, setCapturing, setError, t,
}: Options) {
  const { cameraRef, status: cameraStatus } = camera;
  const capture = useCallback(() => {
    // The shutter is disabled until the camera is ready, and says why (MathScannerChrome).
    if (busy || preview || cameraStatus.kind !== "ready" || !cameraRef.current) return;
    const shotSubject = subject;
    const region = crop.readRegion();
    const aimed = isSolveSubject(shotSubject) || liveFrame.moved();
    const { width: viewWidth, height: viewHeight } = view;
    void runShot(async (isCurrent) => {
      const camera = cameraRef.current;
      if (!camera) return;
      impactMedium();
      setBusy(true);
      setCapturing(true);
      setError(null);
      const photo = await camera.takePictureAsync();
      if (!photo?.uri) {
        if (isCurrent()) setError(t("chat.math_scan_failed"));
        return;
      }
      files.track(photo.uri);
      if (!isCurrent()) {
        files.discard(photo.uri);
        return;
      }
      const pending: PendingAttachment = {
        localUri: photo.uri,
        contentType: "image/jpeg",
        fileName: `${shotSubject}-scan-${Date.now()}.jpg`,
        kind: "image",
      };
      const framed: ShotFraming = {};
      let cropped: { uri: string };
      try {
        cropped = await cropScanImage(photo.uri, (size) => cutShot(
          framed, size, aimed ? regionToImageCrop(region, size.width, size.height, viewWidth, viewHeight) : null,
        ), shotCutMaxEdge(SCAN_MAX_EDGE));
      } catch (error) {
        // The photo could not be cut: the whole photo comes up with the frame where it was aimed.
        console.warn("[scanner] could not cut the shot; showing the whole photo", error instanceof Error ? error.message : typeof error);
        await showShot(pending, shotSubject, isCurrent, framed.inPhoto ?? null);
        return;
      }
      // The full-resolution capture stays until Send, which cuts the crop from it once.
      files.track(cropped.uri);
      if (isCurrent()) resetLive();
      // The framed shot waits on the crop screen: nothing is sent before Send.
      await showShot(shotFile(pending, cropped.uri, photo.uri, framed.cut), shotSubject, isCurrent, framed.inCut ?? null);
    });
  }, [busy, cameraRef, cameraStatus.kind, crop, files, liveFrame, preview, resetLive, runShot, showShot, subject, t, view, setBusy, setCapturing, setError]);


  /** All system pickers return a still for the same manual crop and explicit Send. */
  const openPicker = useCallback(async (source: "photos" | "files" | "camera") => {
    if (busy) return;
    const shotSubject = subject;
    const session = sessionRef.current;
    const isCurrent = () => session === sessionRef.current;
    setBusy(true);
    setError(null);
    try {
      await scheduleIdlePromise();
      if (!isCurrent()) return;
      const pick = source === "camera" ? takeSystemPhoto : source === "files" ? pickImageDocument : pickFromPhotoLibrary;
      const picked = await pick();
      if (!picked) return;
      // The picker copied the image into the cache for the scanner.
      files.track(picked.localUri);
      if (isCurrent()) resetLive();
      await showShot(picked, shotSubject, isCurrent);
    } catch (caught) {
      if (!isCurrent()) return;
      if (caught instanceof NativePickerBusyError || caught instanceof NativePickerTimeoutError) {
        setError(t(source === "files" ? "chat.files_picker_busy" : "chat.picker_busy"));
      } else if (source === "camera") {
        setError(t("chat.math_scan_camera_unavailable"));
      } else {
        setError(t("chat.math_scan_failed"));
      }
    } finally {
      setBusy(false);
    }
  }, [busy, files, resetLive, showShot, subject, t, sessionRef, setBusy, setError]);

  return { capture, openPicker };
}
