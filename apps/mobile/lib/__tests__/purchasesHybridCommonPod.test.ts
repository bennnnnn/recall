/**
 * plugins/purchasesHybridCommonPod.js: the iOS Podfile takes PurchasesHybridCommon's and
 * PurchasesHybridCommonUI's podspecs from RevenueCat's release tag, at the versions the installed
 * RNPurchases.podspec and RNPaywalls.podspec need.
 */
import * as ts from "typescript";

declare const __dirname: string;

/** Node's own modules, as far as this test uses them: the test types leave out @types/node. */
// eslint-disable-next-line @typescript-eslint/no-require-imports -- see above
const { mkdtempSync, rmSync } = require("fs") as {
  mkdtempSync: (prefix: string) => string;
  rmSync: (dir: string, options: { recursive: true; force: true }) => void;
};
// eslint-disable-next-line @typescript-eslint/no-require-imports -- see above
const { tmpdir } = require("os") as { tmpdir: () => string };

type DangerousMod = (cfg: { modRequest: { platformProjectRoot: string; projectRoot: string } }) => Promise<unknown>;

// The mod itself, so a test can run it on a Podfile of its own.
jest.mock("expo/config-plugins", () => ({
  withDangerousMod: (config: object, [, mod]: [string, DangerousMod]) => ({ ...config, mod }),
}));

type Plugin = ((config: object) => { mod: DangerousMod }) & {
  withPodLine: (contents: string, version: string, name?: string) => string;
  requiredVersion: (projectRoot: string, name?: string) => string;
  PODS: { name: string; pkg: string; podspec: string }[];
};
// eslint-disable-next-line @typescript-eslint/no-require-imports -- the config plugin is CommonJS
const plugin: Plugin = require("../../plugins/purchasesHybridCommonPod.js");

const PROJECT_ROOT = ts.sys.resolvePath(`${__dirname}/../..`);
const spec = (version: string) =>
  `https://raw.githubusercontent.com/RevenueCat/purchases-hybrid-common/${version}/PurchasesHybridCommon.podspec`;
const line = (version: string) => `  pod 'PurchasesHybridCommon', :podspec => '${spec(version)}'\n`;

/** Expo's Podfile, cut to the lines around the anchor. */
const PODFILE = [
  "target 'Recall' do\n",
  "  use_expo_modules!\n",
  "\n",
  "  config = use_native_modules!(config_command)\n",
  "end\n",
].join("");

describe("withPodLine", () => {
  it("adds the line after use_expo_modules!", () => {
    expect(plugin.withPodLine(PODFILE, "20.1.0")).toBe(PODFILE.replace("  use_expo_modules!\n", `  use_expo_modules!\n${line("20.1.0")}`));
  });

  it("replaces a line an older prebuild left, so an upgrade never keeps the old podspec", () => {
    // `pnpm ios:sim` prebuilds without --clean: the Podfile keeps what the last one wrote.
    const stale = plugin.withPodLine(PODFILE, "20.1.0");
    const upgraded = plugin.withPodLine(stale, "20.2.0");
    expect(upgraded).toContain(line("20.2.0"));
    expect(upgraded).not.toContain("20.1.0");
    expect(upgraded.match(/pod 'PurchasesHybridCommon'/g)).toHaveLength(1);
    expect(upgraded).toBe(plugin.withPodLine(PODFILE, "20.2.0"));
  });

  it("is unchanged when run again at the same version", () => {
    const once = plugin.withPodLine(PODFILE, "20.1.0");
    expect(plugin.withPodLine(once, "20.1.0")).toBe(once);
  });

  it("reads a Podfile saved with Windows line endings, and keeps them", () => {
    const crlf = PODFILE.replace(/\n/g, "\r\n");
    const once = plugin.withPodLine(crlf, "20.1.0");
    expect(once).toBe(plugin.withPodLine(PODFILE, "20.1.0").replace(/\n/g, "\r\n"));
    const upgraded = plugin.withPodLine(once, "20.2.0");
    expect(upgraded).toBe(plugin.withPodLine(PODFILE, "20.2.0").replace(/\n/g, "\r\n"));
  });

  it("replaces a line left as the file's last, with no newline after it", () => {
    const atEnd = `${PODFILE}  pod 'PurchasesHybridCommon', :podspec => '${spec("20.1.0")}'`;
    const upgraded = plugin.withPodLine(atEnd, "20.2.0");
    expect(upgraded.match(/pod 'PurchasesHybridCommon'/g)).toHaveLength(1);
    expect(upgraded).toBe(plugin.withPodLine(PODFILE, "20.2.0"));
  });

  it("keeps the UI pod's line apart from the core pod's: upgrading one leaves the other", () => {
    const ui = "PurchasesHybridCommonUI";
    const both = plugin.withPodLine(plugin.withPodLine(PODFILE, "21.3.0"), "21.3.0", ui);
    expect(both).toContain(line("21.3.0"));
    expect(both).toContain(`  pod '${ui}', :podspec => 'https://raw.githubusercontent.com/RevenueCat/purchases-hybrid-common/21.3.0/${ui}.podspec'\n`);
    const upgraded = plugin.withPodLine(both, "21.4.0");
    expect(upgraded.match(/pod 'PurchasesHybridCommon'/g)).toHaveLength(1);
    expect(upgraded.match(/pod 'PurchasesHybridCommonUI'/g)).toHaveLength(1);
    expect(upgraded).toContain(line("21.4.0"));
    expect(upgraded).toContain(`/21.3.0/${ui}.podspec`);
  });

  it("fails the prebuild, by name, when the Podfile has no use_expo_modules! line", () => {
    const changed = PODFILE.replace("  use_expo_modules!\n", "  use_expo_modules!(exclude: [])\n");
    expect(() => plugin.withPodLine(changed, "20.1.0")).toThrow(/purchasesHybridCommonPod: .*use_expo_modules!/);
  });
});

describe("the iOS mod", () => {
  let iosDir: string;
  beforeEach(() => {
    iosDir = mkdtempSync(`${tmpdir()}/podfile-`);
  });
  afterEach(() => {
    rmSync(iosDir, { recursive: true, force: true });
  });

  const run = () => plugin({}).mod({ modRequest: { platformProjectRoot: iosDir, projectRoot: PROJECT_ROOT } });
  const podfile = () => ts.sys.readFile(`${iosDir}/Podfile`);

  it("writes, for every pod it lists, the version the installed podspec needs, over a stale one", async () => {
    // Both RevenueCat bridges: the core one and the UI one (react-native-purchases-ui).
    expect(plugin.PODS.map((pod) => pod.name)).toEqual(["PurchasesHybridCommon", "PurchasesHybridCommonUI"]);
    let stale = PODFILE;
    let expected = PODFILE;
    for (const pod of plugin.PODS) {
      const version = plugin.requiredVersion(PROJECT_ROOT, pod.name);
      const podspec = ts.sys.readFile(`${PROJECT_ROOT}/node_modules/${pod.pkg}/${pod.podspec}`);
      expect(podspec).toContain(`"${pod.name}", '${version}'`);
      stale = plugin.withPodLine(stale, "0.0.1", pod.name);
      expected = plugin.withPodLine(expected, version, pod.name);
    }

    for (const name of ["RevenueCat", "RevenueCatUI"]) {
      stale = plugin.withPodLine(stale, "5.106.0", name);
      expected = plugin.withPodLine(expected, "5.112.0", name);
    }
    ts.sys.writeFile(`${iosDir}/Podfile`, stale);
    await run();
    expect(podfile()).toBe(expected);
    await run();
    expect(podfile()).toBe(expected);
    for (const name of ["RevenueCat", "RevenueCatUI"]) {
      expect(podfile()).toContain(`https://raw.githubusercontent.com/RevenueCat/purchases-ios/5.112.0/${name}.podspec`);
      expect(podfile()?.split(`pod '${name}'`)).toHaveLength(2);
    }
  });

  it("rejects, and leaves the Podfile alone, when the anchor is missing", async () => {
    ts.sys.writeFile(`${iosDir}/Podfile`, "target 'Recall' do\nend\n");
    await expect(run()).rejects.toThrow(/purchasesHybridCommonPod: .*use_expo_modules!/);
    expect(podfile()).toBe("target 'Recall' do\nend\n");
  });
});
