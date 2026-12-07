import { MATH_CAMERA_PROMPT } from "@/lib/math/cameraPrompt";

/** The scanner's tabs, in order. */
export const SCANNER_SUBJECTS = ["math", "physics", "chemistry", "other"] as const;

export type ScannerSubject = (typeof SCANNER_SUBJECTS)[number];

/**
 * The tabs whose scan is sent at once with the subject's caption, which the API reads
 * (`services/subject_scan.py`). Other is any page a student photographs: its photo goes
 * into the composer with no caption, and the turn reads it as any photo.
 */
export type SolveSubject = Exclude<ScannerSubject, "other">;

export const PHYSICS_CAMERA_PROMPT =
  "Solve the physics problem in this image step by step.";
export const CHEMISTRY_CAMERA_PROMPT =
  "Solve the chemistry problem in this image step by step.";

export const SCANNER_CAMERA_PROMPTS: Record<SolveSubject, string> = {
  math: MATH_CAMERA_PROMPT,
  physics: PHYSICS_CAMERA_PROMPT,
  chemistry: CHEMISTRY_CAMERA_PROMPT,
};

/** True for a tab that solves its scan; false for Other, which only attaches the photo. */
export function isSolveSubject(subject: ScannerSubject): subject is SolveSubject {
  return subject !== "other";
}

export function scannerCameraPrompt(subject: SolveSubject): string {
  return SCANNER_CAMERA_PROMPTS[subject];
}

export function composerTextAfterSubjectScan(
  existing: string,
  subject: SolveSubject,
): string {
  const prompt = scannerCameraPrompt(subject);
  return existing.trim() ? `${prompt}\n\n${existing}` : prompt;
}
