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
    ? ['babel-preset-expo', { unstable_transformProfile: 'hermes-stable' }]
    : 'babel-preset-expo';
  return {
    presets: [preset],
    plugins,
  };
};
