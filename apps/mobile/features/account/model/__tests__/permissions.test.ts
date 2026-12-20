import { readPermission } from "@/features/account/model/permissions";

const mockRead = jest.fn();
jest.mock("expo-image-picker", () => ({
  getMediaLibraryPermissionsAsync: () => mockRead(),
  getCameraPermissionsAsync: () => mockRead(),
}));
jest.mock("expo-notifications", () => ({ getPermissionsAsync: () => mockRead() }));
jest.mock("expo-location", () => ({ getForegroundPermissionsAsync: () => mockRead() }));
jest.mock("expo-audio", () => ({ getRecordingPermissionsAsync: () => mockRead() }));

it("reads five access states without requesting permission", async () => {
  mockRead.mockResolvedValueOnce({ status: "granted", accessPrivileges: "limited" });
  expect(await readPermission("photos")).toBe("limited");
  mockRead.mockResolvedValueOnce({ status: "denied", canAskAgain: false });
  expect(await readPermission("camera")).toBe("blocked");
  mockRead.mockResolvedValueOnce({ status: "undetermined" });
  expect(await readPermission("location")).toBe("askable");
  mockRead.mockResolvedValueOnce({ status: "denied", canAskAgain: true });
  expect(await readPermission("microphone")).toBe("denied");
  mockRead.mockResolvedValueOnce({ status: "granted" });
  expect(await readPermission("notifications")).toBe("granted");
  mockRead.mockRejectedValueOnce(new Error("native module unavailable"));
  expect(await readPermission("camera")).toBe("unknown");
});
