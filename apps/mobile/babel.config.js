// The preset ships inside `expo`, not as a dependency of this app: under pnpm's strict layout it
// is not resolvable from here, so it is named by path. Metro's own transformer finds it from expo,
// but a release bundle's tree-shaking pass loads this file with @babel/core directly, which
// failed with "Cannot find module 'babel-preset-expo'".
const PRESET = require.resolve('babel-preset-expo', { paths: [require.resolve('expo/package.json')] });

module.exports = function (api) {
  // Re-evaluate when NODE_ENV flips so the test env gets its extra plugin.
  api.cache.using(() => process.env.NODE_ENV);
  const test = process.env.NODE_ENV === 'test';
  const plugins = [];
  if (test) {
    // Jest (CJS) cannot execute native import(); Metro handles it in app
    // builds, so only lower it away for tests.
    plugins.push('@babel/plugin-transform-dynamic-import');
  }
  // VisionCamera frame callbacks and Reanimated 4 share the Worklets runtime.
  // Keep this last so worklet functions are transformed after other plugins.
  plugins.push('react-native-worklets/plugin');
  // Jest compiles with the phone's syntax profile. Metro tells the preset the engine is
  // Hermes, which keeps destructuring, classes and for-of as written; Jest names no
  // engine, so the preset fell back to the old profile that lowers them onto
  // @babel/runtime helpers the phone never runs (since 7.29.16 its array destructuring
  // helper made the render benchmarks about 50% slower).
  const preset = test
    ? [PRESET, { unstable_transformProfile: 'hermes-stable' }]
    : PRESET;
  return {
    presets: [preset],
    plugins,
  };
};
