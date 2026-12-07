/**
 * Android push needs Firebase: the build points `android.googleServicesFile` at the EAS file
 * variable GOOGLE_SERVICES_JSON when it is there, and sets nothing without it (a local build).
 */
import type { ExpoConfig } from "expo/config";

import appConfig from "../../app.config";

function resolvedConfig(file: string | undefined): ExpoConfig {
  const before = process.env.GOOGLE_SERVICES_JSON;
  if (file === undefined) delete process.env.GOOGLE_SERVICES_JSON;
  else process.env.GOOGLE_SERVICES_JSON = file;
  try {
    return appConfig({ projectRoot: "", staticConfigPath: null, packageJsonPath: null, config: {} });
  } finally {
    if (before === undefined) delete process.env.GOOGLE_SERVICES_JSON;
    else process.env.GOOGLE_SERVICES_JSON = before;
  }
}

describe("Android push config", () => {
  it("points Android at the google-services.json EAS gives the build", () => {
    expect(resolvedConfig("/build/google-services.json").android?.googleServicesFile).toBe(
      "/build/google-services.json",
    );
  });

  it("sets no Firebase file without the variable", () => {
    expect(resolvedConfig(undefined).android).not.toHaveProperty("googleServicesFile");
    expect(resolvedConfig("  ").android).not.toHaveProperty("googleServicesFile");
  });
});
