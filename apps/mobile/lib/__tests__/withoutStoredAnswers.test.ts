/** plugins/withoutStoredAnswers.js: the iOS app turns off the system's store of answers at launch. */
import appJson from "../../app.json";

// eslint-disable-next-line @typescript-eslint/no-require-imports -- a config plugin is CommonJS, as Expo loads it
const { withoutStoredAnswers } = require("../../plugins/withoutStoredAnswers.js") as {
  withoutStoredAnswers: (source: string) => string;
};

/** Expo 58's AppDelegate.swift, its launch alone. */
const TEMPLATE = `@main
class AppDelegate: ExpoAppDelegate, ExpoReactNativeFactoryProvider {
  public override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
  ) -> Bool {
    let delegate = ReactNativeDelegate()
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }
}
`;

it("empties the store and turns it off before anything else at launch", () => {
  const out = withoutStoredAnswers(TEMPLATE);
  const off = out.indexOf("URLCache.shared = URLCache(memoryCapacity: 0, diskCapacity: 0)");
  expect(out.indexOf("URLCache.shared.removeAllCachedResponses()")).toBeLessThan(off);
  expect(out.indexOf("-> Bool {")).toBeLessThan(off);
  expect(off).toBeGreaterThan(0);
  expect(off).toBeLessThan(out.indexOf("let delegate"));
});

it("changes nothing when applied again", () => {
  const once = withoutStoredAnswers(TEMPLATE);
  expect(withoutStoredAnswers(once)).toBe(once);
});

it("fails the prebuild when the template has no launch to add to", () => {
  expect(() => withoutStoredAnswers("class AppDelegate {}")).toThrow(/withoutStoredAnswers/);
});

it("is in the app's config", () => {
  expect(appJson.expo.plugins).toContain("./plugins/withoutStoredAnswers.js");
});
