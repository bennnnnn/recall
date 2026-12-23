const mockConstants: {
  expoConfig?: { version?: string };
  platform?: Record<string, unknown>;
} = {};
// One object the mocks read when called, so every load sees the current test's value.
const mockState: {
  updates: { updateId: string | null; isEmbeddedLaunch: boolean; channel?: string | null } | null;
  application: { nativeApplicationVersion: string | null; nativeBuildVersion: string | null } | null;
} = { updates: null, application: null };

let mockExpoGo = false;
jest.mock("@/lib/expoRuntime", () => ({ isExpoGo: () => mockExpoGo }));
jest.mock("expo-constants", () => ({ __esModule: true, default: mockConstants }));
jest.mock("expo-modules-core", () => ({
  requireOptionalNativeModule: (name: string) =>
    (name === "ExpoUpdates" && mockState.updates) || (name === "ExpoApplication" && mockState.application)
      ? {}
      : null,
}));
jest.mock(
  "expo-application",
  () => ({
    get nativeApplicationVersion() {
      return mockState.application?.nativeApplicationVersion ?? null;
    },
    get nativeBuildVersion() {
      return mockState.application?.nativeBuildVersion ?? null;
    },
  }),
);
jest.mock(
  "expo-updates",
  () => ({
    get updateId() {
      return mockState.updates?.updateId ?? null;
    },
    get isEmbeddedLaunch() {
      return mockState.updates?.isEmbeddedLaunch ?? true;
    },
    get channel() {
      return mockState.updates?.channel ?? null;
    },
  }),
  { virtual: true },
);

function load() {
  let mod!: typeof import("@/lib/appVersion");
  jest.isolateModules(() => {
    mod = jest.requireActual<typeof import("@/lib/appVersion")>("@/lib/appVersion");
  });
  return mod;
}

beforeEach(() => {
  mockConstants.expoConfig = { version: "1.4.0" };
  mockConstants.platform = undefined;
  mockExpoGo = false;
  mockState.updates = null;
  mockState.application = null;
});

it("names the installed binary's version, not the one an over-the-air update was published from", () => {
  // An update published from a 1.4.0 tree runs on a 1.5.0 binary: the API gates on 1.5.0.
  mockState.application = { nativeApplicationVersion: "1.5.0", nativeBuildVersion: "51" };
  mockState.updates = { updateId: "ab12cd34-0000-4000-8000-000000000000", isEmbeddedLaunch: false };
  mockConstants.platform = { ios: { buildNumber: "42" } };
  expect(load().appVersion()).toMatchObject({ version: "1.5.0", build: "51" });
});

it("reads the project's config in Expo Go, whose own version is Expo Go's", () => {
  mockState.application = { nativeApplicationVersion: "2.33.0", nativeBuildVersion: "300" };
  mockExpoGo = true;
  expect(load().appVersion()).toMatchObject({ version: "1.4.0", build: null });
});

it("shows the binary's own build number next to the version", () => {
  mockConstants.platform = { ios: { buildNumber: "42" } };
  const { appVersion, versionLabel } = load();
  expect(versionLabel(appVersion())).toBe("1.4.0 (42)");
  mockConstants.platform = { android: { versionCode: 17 } };
  expect(load().appVersion().build).toBe("17");
});

it("has no build in Expo Go, and no update when the built-in bundle runs", () => {
  mockState.updates = { updateId: "ab12cd34-0000-4000-8000-000000000000", isEmbeddedLaunch: true };
  const { appVersion, versionLabel } = load();
  const app = appVersion();
  expect(versionLabel(app)).toBe("1.4.0");
  expect(app.update).toBeNull();
});

it("names the over-the-air update it runs by its id's first block", () => {
  mockState.updates = { updateId: "ab12cd34-0000-4000-8000-000000000000", isEmbeddedLaunch: false };
  expect(load().appVersion().update).toBe("ab12cd34");
});

it("names the update channel the build listens on, and none without expo-updates", () => {
  expect(load().updateChannel()).toBeNull();
  mockState.updates = { updateId: null, isEmbeddedLaunch: true, channel: "preview" };
  expect(load().updateChannel()).toBe("preview");
  mockState.updates = { updateId: null, isEmbeddedLaunch: true, channel: "" };
  expect(load().updateChannel()).toBeNull();
});
