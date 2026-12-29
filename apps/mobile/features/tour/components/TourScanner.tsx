import { useEffect, useMemo } from "react";
import { Image, StyleSheet, View } from "react-native";

import { MathScannerChrome } from "@/features/scanner/components/MathScannerChrome";
import { MathScannerCropOverlay } from "@/features/scanner/components/MathScannerCropOverlay";
import { ScannerPreviewImage } from "@/features/scanner/components/ScannerPreviewImage";
import { useMathScannerCrop } from "@/features/scanner/hooks/useMathScannerCrop";
import { containedPhotoRegion, photoBoxToViewRegion, scanChromeInset } from "@/features/scanner/model/scannerRegion";
import type { Stage } from "@/features/tour/components/stage";
import { useTheme } from "@/lib/theme/colors";
import { useReduceMotion } from "@/lib/theme/motion";

export type ScanPhase = "aiming" | "found" | "taking" | "taken";

/** The page the tour scans, in place of what a camera would see (no permission is asked for here). */
const WORKSHEET = require("@/assets/images/tour-worksheet.jpg");
const SHEET = { uri: Image.resolveAssetSource(WORKSHEET)?.uri ?? "", width: 920, height: 556 };
/** Where its equation is, as shares of the photo: the crop sent is `tour-equation.jpg`. */
const EQUATION = { x: 100 / SHEET.width, y: 145 / SHEET.height, width: 700 / SHEET.width, height: 130 / SHEET.height };

const nothing = () => {};

/** The scanner's own screen: its frame, tabs and buttons, over a photo instead of the camera. */
export function TourScanner({ stage, phase }: { stage: Stage; phase: ScanPhase }) {
  const theme = useTheme();
  const { width, height, insets } = stage;
  const taken = phase === "taken";
  const inset = useMemo(() => scanChromeInset(width, height, insets), [height, insets, width]);
  const crop = useMathScannerCrop({
    windowWidth: width,
    windowHeight: height,
    inset,
    preview: taken,
    reduceMotion: useReduceMotion(),
    onZoom: nothing,
  });
  const frame = useMemo(() => containedPhotoRegion(SHEET.width, SHEET.height, width, height, inset), [height, inset, width]);
  const { fitRegion } = crop;
  // As on a real shot: the frame closes in on the problem.
  useEffect(() => {
    if (taken) fitRegion(photoBoxToViewRegion(EQUATION, frame));
  }, [fitRegion, frame, taken]);
  return (
    <View style={[StyleSheet.absoluteFill, { backgroundColor: theme.mediaScrim }]} testID={`tour-scanner-${phase}`}>
      <ScannerPreviewImage uri={SHEET.uri} frame={frame} view={stage} />
      <MathScannerCropOverlay
        regionGesture={crop.regionGesture}
        handles={crop.handles}
        regionStyle={crop.regionStyle}
        maskTopStyle={crop.maskTopStyle}
        maskBottomStyle={crop.maskBottomStyle}
        maskLeftStyle={crop.maskLeftStyle}
        maskRightStyle={crop.maskRightStyle}
        liveStatus={phase === "aiming" ? "detecting" : phase === "taken" ? "idle" : "ready"}
        onGrow={nothing}
        onShrink={nothing}
      />
      <MathScannerChrome
        insets={insets}
        granted
        preview={taken}
        busy={false}
        capturing={phase === "taking"}
        torchOn={false}
        subject="math"
        error={null}
        onClose={nothing}
        onSubjectChange={nothing}
        onToggleTorch={nothing}
        onOpenPhotos={nothing}
        onOpenFiles={nothing}
        onCapture={nothing}
        onRetake={nothing}
        onSend={nothing}
      />
    </View>
  );
}
