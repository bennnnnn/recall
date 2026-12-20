import type { Translate } from "@/lib/i18n/translate";

export const DEVICE_PERMISSIONS = {
  camera: "settings.camera",
  microphone: "settings.microphone",
  photos: "settings.photos",
  location: "settings.location_access",
  notifications: "settings.notifications",
} as const;

export type DevicePermission = keyof typeof DEVICE_PERMISSIONS;
const LABELS = {
  granted: "settings.allowed",
  limited: "settings.limited",
  blocked: "settings.blocked",
  denied: "settings.denied",
  askable: "settings.not_requested",
  unknown: "settings.permission_unknown",
} as const;
export type PermissionState = keyof typeof LABELS;

export function permissionLabel(state: PermissionState, t: Translate): string {
  return t(LABELS[state]);
}

// Reading access must never ask for it, take a photo or read a location.
async function readAccess(kind: DevicePermission) {
  switch (kind) {
    case "camera": return (await import("expo-image-picker")).getCameraPermissionsAsync();
    case "microphone": return (await import("expo-audio")).getRecordingPermissionsAsync();
    case "photos": return (await import("expo-image-picker")).getMediaLibraryPermissionsAsync();
    case "location": return (await import("expo-location")).getForegroundPermissionsAsync();
    case "notifications": return (await import("expo-notifications")).getPermissionsAsync();
  }
}

export async function readPermission(kind: DevicePermission): Promise<PermissionState> {
  try {
    const access = await readAccess(kind);
    if ("accessPrivileges" in access && access.accessPrivileges === "limited") return "limited";
    if (access.status === "granted") return "granted";
    if (access.canAskAgain === false) return "blocked";
    return access.status === "denied" ? "denied" : "askable";
  } catch {
    return "unknown";
  }
}
