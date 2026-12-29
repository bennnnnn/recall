const { withAppDelegate } = require("expo/config-plugins");

/**
 * iOS keeps a copy of every answer the app's requests get, in a plain file (Library/Caches), whatever
 * the server says about storing it. The sign-in's were among them, tokens included, which
 * belong in the keychain alone. And a stored 401 was handed to the app in place of a later 304:
 * someone who signed out and in again was signed out at once (seen 2026-12-29). The app keeps
 * its own copies of what it reads again (lib/api/client.ts, expo-image), so it needs none of these.
 */
const LINES = `    // plugins/withoutStoredAnswers.js: no answer is kept in URLCache's file, an older build's included.
    URLCache.shared.removeAllCachedResponses()
    URLCache.shared = URLCache(memoryCapacity: 0, diskCapacity: 0)
`;

/** The first line of `didFinishLaunchingWithOptions`: before anything makes a request. */
const LAUNCH = /didFinishLaunchingWithOptions launchOptions:[^{]*\{\r?\n/;

/** AppDelegate.swift with the lines added once. */
function withoutStoredAnswers(source) {
  if (source.includes(LINES)) return source;
  if (!LAUNCH.test(source)) {
    throw new Error("withoutStoredAnswers: AppDelegate.swift has no didFinishLaunchingWithOptions to add to");
  }
  return source.replace(LAUNCH, (launch) => launch + LINES);
}

module.exports = (config) =>
  withAppDelegate(config, (mod) => {
    mod.modResults.contents = withoutStoredAnswers(mod.modResults.contents);
    return mod;
  });
module.exports.withoutStoredAnswers = withoutStoredAnswers;
