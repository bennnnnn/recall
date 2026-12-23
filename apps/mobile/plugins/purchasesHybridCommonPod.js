const { withDangerousMod } = require("expo/config-plugins");
const fs = require("fs");
const path = require("path");

/**
 * react-native-purchases pins PurchasesHybridCommon to one version, and RevenueCat can publish
 * a release before CocoaPods trunk has it: 11.0.0 needs 20.1.0, which trunk never received
 * (its Nov 1-7 2026 freeze), so `pod install` failed on every fresh iOS build. Since 12.0
 * RevenueCat publishes PurchasesHybridCommon to trunk no more (Swift Package Manager only), and
 * react-native-purchases-ui pins PurchasesHybridCommonUI the same way. The Podfile takes each
 * version's podspec from RevenueCat's own release tag. Both bridges also pin
 * native SDKs that are absent from trunk. Keep that mapping explicit so an
 * upgrade cannot silently mix SDKs or require a network call during prebuild.
 */
const PODS = [
  { name: "PurchasesHybridCommon", pkg: "react-native-purchases", podspec: "RNPurchases.podspec" },
  { name: "PurchasesHybridCommonUI", pkg: "react-native-purchases-ui", podspec: "RNPaywalls.podspec" },
];

// From purchases-hybrid-common/21.12.0/{PurchasesHybridCommon,PurchasesHybridCommonUI}.podspec.
const NATIVE_VERSION = new Map([["21.12.0", "5.112.0"]]);
const NATIVE_PODS = ["RevenueCat", "RevenueCatUI"];

function podOf(name) {
  const pod = PODS.find((entry) => entry.name === name);
  if (!pod) throw new Error(`purchasesHybridCommonPod: no pod named ${name}`);
  return pod;
}

function requiredVersion(projectRoot, name = "PurchasesHybridCommon") {
  const pod = podOf(name);
  const podspec = path.join(
    path.dirname(require.resolve(`${pod.pkg}/package.json`, { paths: [projectRoot] })),
    pod.podspec,
  );
  const match = fs.readFileSync(podspec, "utf8").match(new RegExp(`dependency\\s+"${name}",\\s*'([^']+)'`));
  if (!match) throw new Error(`purchasesHybridCommonPod: ${pod.podspec} names no ${name} version`);
  return match[1];
}

/** The line it goes after, with its line ending: a Podfile saved on Windows ends in \r\n. */
const ANCHOR = / {2}use_expo_modules!(\r?\n)/;
/**
 * Any line this plugin (or a hand edit) left for pod `name`, one written for an older version
 * included: with either line ending, or none when it is the file's last line. The closing quote
 * keeps PurchasesHybridCommon's pattern off PurchasesHybridCommonUI's line.
 */
const podLine = (name) => new RegExp(`^[ \\t]*pod ['"]${name}['"][^\\r\\n]*(?:\\r?\\n|$)`, "gm");

/**
 * The Podfile with exactly one line for pod `name` (PurchasesHybridCommon unless named), for
 * `version`, after `use_expo_modules!`. A prebuild without --clean keeps the Podfile it wrote
 * before, so a line for the last version is replaced, never kept: `pod install` would fail on
 * the mismatch.
 */
function withPodLine(contents, version, name = "PurchasesHybridCommon") {
  const native = NATIVE_PODS.includes(name);
  if (!native) podOf(name);
  const repo = native ? "purchases-ios" : "purchases-hybrid-common";
  const spec = `https://raw.githubusercontent.com/RevenueCat/${repo}/${version}/${name}.podspec`;
  const rest = contents.replace(podLine(name), "");
  if (!ANCHOR.test(rest)) {
    throw new Error(
      `purchasesHybridCommonPod: ios/Podfile has no \`  use_expo_modules!\` line to add ${name} ` +
        "after, so `pod install` would look for it on CocoaPods trunk, which lacks it. Expo's Podfile " +
        "template changed: update ANCHOR in plugins/purchasesHybridCommonPod.js.",
    );
  }
  return rest.replace(ANCHOR, (anchor, eol) => `${anchor}  pod '${name}', :podspec => '${spec}'${eol}`);
}

function withPurchasesHybridCommonPod(config) {
  return withDangerousMod(config, [
    "ios",
    async (cfg) => {
      const podfilePath = path.join(cfg.modRequest.platformProjectRoot, "Podfile");
      const contents = await fs.promises.readFile(podfilePath, "utf8");
      let next = contents;
      const versions = PODS.map(({ name }) => requiredVersion(cfg.modRequest.projectRoot, name));
      const native = NATIVE_VERSION.get(versions[0]);
      if (!native || versions.some((version) => version !== versions[0])) {
        throw new Error(`purchasesHybridCommonPod: verify purchases-ios pins for hybrid versions ${versions.join(", ")}`);
      }
      for (const { name } of PODS) next = withPodLine(next, versions[0], name);
      for (const name of NATIVE_PODS) next = withPodLine(next, native, name);
      if (next !== contents) await fs.promises.writeFile(podfilePath, next);
      return cfg;
    },
  ]);
}

module.exports = withPurchasesHybridCommonPod;
module.exports.withPodLine = withPodLine;
module.exports.requiredVersion = requiredVersion;
module.exports.PODS = PODS;
