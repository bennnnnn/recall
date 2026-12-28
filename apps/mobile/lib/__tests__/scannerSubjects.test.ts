import {
  CHEMISTRY_CAMERA_PROMPT,
  PHYSICS_CAMERA_PROMPT,
  SCANNER_CAMERA_PROMPTS,
  SCANNER_SUBJECTS,
  composerTextAfterSubjectScan,
  isSolveSubject,
  scannerCameraPrompt,
} from "@/lib/scanner/subjects";

describe("scanner subjects", () => {
  it("maps each subject to a distinct protocol prompt", () => {
    expect(scannerCameraPrompt("math")).toContain("math problem");
    expect(scannerCameraPrompt("physics")).toBe(PHYSICS_CAMERA_PROMPT);
    expect(scannerCameraPrompt("chemistry")).toBe(CHEMISTRY_CAMERA_PROMPT);
  });

  it("always carries the selected subject while preserving a typed caption", () => {
    expect(composerTextAfterSubjectScan("", "physics")).toBe(PHYSICS_CAMERA_PROMPT);
    expect(composerTextAfterSubjectScan("my own caption", "chemistry")).toBe(
      `${CHEMISTRY_CAMERA_PROMPT}\n\nmy own caption`,
    );
  });

  it("ends on General, the one tab that solves nothing and has no caption", () => {
    expect(SCANNER_SUBJECTS).toEqual(["math", "physics", "chemistry", "other"]);
    expect(SCANNER_SUBJECTS.filter(isSolveSubject)).toEqual(["math", "physics", "chemistry"]);
    // The API reads a scan's subject from its caption alone: Other sends none.
    expect(Object.keys(SCANNER_CAMERA_PROMPTS)).not.toContain("other");
  });
});
