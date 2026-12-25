/**
 * A release bundle's tree-shaking pass loads babel.config.js with @babel/core from the app's own
 * folder, where pnpm exposes no `babel-preset-expo`: the preset must be named by its path, or a
 * store build fails with "Cannot find module" while every dev build and test works.
 */
type Config = { presets: (string | [string, object])[] };

// eslint-disable-next-line @typescript-eslint/no-require-imports -- the config is CommonJS
const config = require("../../babel.config.js") as (api: { cache: { using: () => void } }) => Config;

it.each(["production", "test"] as const)("names expo's preset by its path (%s)", (env) => {
  const before = process.env;
  process.env = { ...before, NODE_ENV: env };
  try {
    const [preset] = config({ cache: { using: () => undefined } }).presets;
    expect(Array.isArray(preset) ? preset[0] : preset).toMatch(/^\/.*\/babel-preset-expo\//);
  } finally {
    process.env = before;
  }
});
