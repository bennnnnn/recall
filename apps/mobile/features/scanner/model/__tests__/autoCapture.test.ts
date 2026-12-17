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
});
