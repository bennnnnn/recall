/**
 * Android push needs Firebase: the build points `android.googleServicesFile` at the committed
 * apps/mobile/google-services.json when it exists, and sets nothing without it. One committed
 * path, so `eas build`, `eas update` and the update workflow's fingerprint check agree.
 */
import type { ExpoConfig } from "expo/config";

const mockExistsSync = jest.fn<boolean, [string]>();
jest.mock("fs", () => ({
  ...jest.requireActual<Record<string, unknown>>("fs"),
  existsSync: (path: string) => mockExistsSync(path),
}));

// After the mock, so app.config.ts reads the stub.
// eslint-disable-next-line import/first
import appConfig from "../../app.config";

function resolvedConfig(fileExists: boolean): ExpoConfig {
  mockExistsSync.mockImplementation((path) =>
    path.endsWith("google-services.json") ? fileExists : false,
  );
  return appConfig({ projectRoot: "", staticConfigPath: null, packageJsonPath: null, config: {} });
}

describe("Android push config", () => {
  it("points Android at the committed google-services.json", () => {
    expect(resolvedConfig(true).android?.googleServicesFile).toBe("./google-services.json");
    expect(mockExistsSync).toHaveBeenCalledWith(expect.stringMatching(/apps\/mobile\/google-services\.json$/));
  });

  it("sets no Firebase file while it is not committed", () => {
    expect(resolvedConfig(false).android).not.toHaveProperty("googleServicesFile");
  });

  it("reads no EAS file variable", () => {
    process.env.GOOGLE_SERVICES_JSON = "/build/google-services.json";
    try {
      expect(resolvedConfig(false).android).not.toHaveProperty("googleServicesFile");
    } finally {
      delete process.env.GOOGLE_SERVICES_JSON;
    }
  });
});
