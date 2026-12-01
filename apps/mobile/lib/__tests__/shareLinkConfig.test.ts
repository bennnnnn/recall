/**
 * A shared chat's link (`https://{host}/s/{id}`) opens in Recall when it is installed: the build
 * names the host EXPO_PUBLIC_SHARE_HOST gives, for iOS universal links and Android app links,
 * and nothing else. Native: a change needs a new build.
 */
import type { ExpoConfig } from "expo/config";

import appConfig, { shareLinkHost } from "../../app.config";

function resolvedConfig(host: string | undefined): ExpoConfig {
  const before = process.env.EXPO_PUBLIC_SHARE_HOST;
  if (host === undefined) delete process.env.EXPO_PUBLIC_SHARE_HOST;
  else process.env.EXPO_PUBLIC_SHARE_HOST = host;
  try {
    return appConfig({ projectRoot: "", staticConfigPath: null, packageJsonPath: null, config: {} });
  } finally {
    if (before === undefined) delete process.env.EXPO_PUBLIC_SHARE_HOST;
    else process.env.EXPO_PUBLIC_SHARE_HOST = before;
  }
}

describe("share link host", () => {
  it.each([
    ["recall.app", "recall.app"],
    [" Share.Recall.App ", "share.recall.app"],
    ["https://recall.app", null],
    ["recall.app/s", null],
    ["localhost", null],
    ["", null],
    [undefined, null],
  ])("reads %p as %p", (value, host) => {
    expect(shareLinkHost(value)).toBe(host);
  });

  it("names the host for universal links and a verified app link to /s/ only", () => {
    const config = resolvedConfig("recall.app");

    expect(config.ios?.associatedDomains).toEqual(["applinks:recall.app"]);
    const links = (config.android?.intentFilters ?? []).filter((filter) => filter.autoVerify);
    expect(links).toEqual([
      {
        action: "VIEW",
        autoVerify: true,
        category: ["BROWSABLE", "DEFAULT"],
        data: [{ scheme: "https", host: "recall.app", pathPrefix: "/s/" }],
      },
    ]);
  });

  it("opens nothing in the app without a host", () => {
    const config = resolvedConfig(undefined);

    expect(config.ios?.associatedDomains).toBeUndefined();
    expect((config.android?.intentFilters ?? []).some((filter) => filter.autoVerify)).toBe(false);
  });
});
