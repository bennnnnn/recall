import { autoCaptureArmed } from "@/features/scanner/model/autoCapture";

describe("autoCaptureArmed", () => {
  it("takes a steady read no shot has taken", () => {
    expect(autoCaptureArmed("2x + 3 = 7", null)).toBe(true);
    expect(autoCaptureArmed("2x + 3 = 7", "x^2 - 5x + 6 = 0")).toBe(true);
  });

  it("waits with no steady text", () => {
    expect(autoCaptureArmed(null, null)).toBe(false);
    expect(autoCaptureArmed("", null)).toBe(false);
  });

  it("does not take the text the last shot took, read a little differently", () => {
    expect(autoCaptureArmed("2x + 3 = 7", "2x + 3 = 7")).toBe(false);
    expect(autoCaptureArmed("2x + 3 = 7.", "2x + 3 = 7")).toBe(false);
    expect(autoCaptureArmed("2X + 3 = 7", "2x + 3 = 7")).toBe(false);
  });

  // Review of #3105: a changed value or sign is a new problem, though most letters match.
  it("takes a problem whose numbers or signs changed", () => {
    expect(autoCaptureArmed("2x + 3 = 8", "2x + 3 = 7")).toBe(true);
    expect(autoCaptureArmed("2x - 3 = 7", "2x + 3 = 7")).toBe(true);
    const question = "A car accelerates from rest at 3 m/s^2 for 12 s. How far does it travel?";
    expect(autoCaptureArmed(question.replace("12 s", "15 s"), question)).toBe(true);
    expect(autoCaptureArmed(question.replace("travel?", "travel ?"), question)).toBe(false);
  });
});
