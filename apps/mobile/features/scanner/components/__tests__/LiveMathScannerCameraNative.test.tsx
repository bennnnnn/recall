import React from "react";
import { render } from "@testing-library/react-native";

import { LiveMathScannerCameraNative } from "@/features/scanner/components/LiveMathScannerCameraNative";
import {
  LIVE_READ_INTERVAL_MS,
  STEADY_READ_INTERVAL_MS,
  STEADY_SLOWDOWN_AFTER_MS,
} from "@/features/scanner/model/frameThrottle";

// Review of #3168: the pace was tested alone; this drives the component's own frame worklet,
// so the wiring (the worklet reading the pace, each read telling it) is what is checked.
type Frame = { width: number; height: number; dispose: () => void };
const mockFrames: { onFrame: ((frame: Frame) => void) | null } = { onFrame: null };
const mockRecognize = jest.fn(() => ({ text: "2x + 3 = 7" }));

jest.mock("react-native-vision-camera", () => {
  const ReactNative = jest.requireActual<typeof import("react")>("react");
  const { View } = jest.requireActual<typeof import("react-native")>("react-native");
  return {
    Camera: ReactNative.forwardRef(function MockCamera(_props: object, _ref: React.Ref<unknown>) {
      return ReactNative.createElement(View, { testID: "camera" });
    }),
    CommonResolutions: { VGA_16_9: { width: 640, height: 360 }, UHD_4_3: { width: 4000, height: 3000 } },
    useCameraDevice: () => ({ minZoom: 1, maxZoom: 4, hasTorch: false, supportsDistortionCorrection: false }),
    useFrameOutput: (config: { onFrame: (frame: Frame) => void }) => {
      mockFrames.onFrame = config.onFrame;
      return {};
    },
    usePhotoOutput: () => ({}),
  };
});
jest.mock("react-native-vision-camera-mlkit", () => ({
  useTextRecognition: () => ({ textRecognition: mockRecognize }),
}));
// The camera thread's shared values as plain boxes, and its hop to JS as a plain call.
jest.mock("react-native-worklets", () => ({
  createSynchronizable: <T,>(initial: T) => {
    let value = initial;
    return { getDirty: () => value, getBlocking: () => value, setBlocking: (next: T) => { value = next; } };
  },
  scheduleOnRN: (fn: (...args: unknown[]) => void, ...args: unknown[]) => fn(...args),
}));

const props = {
  active: true,
  torchOn: false,
  zoom: 0,
  scanRegion: { x: 0.1, y: 0.3, width: 0.8, height: 0.3 },
  viewSize: { width: 390, height: 844 },
  subject: "math" as const,
  readEpoch: 0,
  onReady: jest.fn(),
  onError: jest.fn(),
  onDetectionChange: jest.fn(),
};

/** Frames every 50 ms for ``ms``; the times the frame was read. */
function runFrames(from: number, ms: number): number[] {
  const reads: number[] = [];
  for (let now = from; now < from + ms; now += 50) {
    jest.spyOn(Date, "now").mockReturnValue(now);
    const before = mockRecognize.mock.calls.length;
    mockFrames.onFrame?.({ width: 640, height: 360, dispose: () => undefined });
    if (mockRecognize.mock.calls.length > before) reads.push(now);
  }
  return reads;
}

const gaps = (reads: number[]) => reads.slice(1).map((at, i) => at - reads[i]!);

afterEach(() => jest.restoreAllMocks());

it("reads at full pace while text settles, then slower once the reading has held still", async () => {
  await render(<LiveMathScannerCameraNative {...props} />);
  const start = 100_000;
  const early = runFrames(start, 1_000);
  expect(new Set(gaps(early))).toEqual(new Set([LIVE_READ_INTERVAL_MS]));
  const late = runFrames(start + 1_000, STEADY_SLOWDOWN_AFTER_MS + 3_000);
  expect(gaps(late).slice(-3)).toEqual([STEADY_READ_INTERVAL_MS, STEADY_READ_INTERVAL_MS, STEADY_READ_INTERVAL_MS]);
});

it("reads at full pace again as soon as the text changes", async () => {
  await render(<LiveMathScannerCameraNative {...props} />);
  const start = 200_000;
  runFrames(start, STEADY_SLOWDOWN_AFTER_MS + 2_000);
  mockRecognize.mockImplementation(() => ({ text: "5y - 1 = 9" }));
  const after = runFrames(start + STEADY_SLOWDOWN_AFTER_MS + 2_000, 1_500);
  // The first read after the change may wait out the slow interval; then full pace.
  expect(gaps(after).slice(1, 4)).toEqual([LIVE_READ_INTERVAL_MS, LIVE_READ_INTERVAL_MS, LIVE_READ_INTERVAL_MS]);
  mockRecognize.mockImplementation(() => ({ text: "2x + 3 = 7" }));
});
