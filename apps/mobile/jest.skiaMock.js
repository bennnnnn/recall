/**
 * Jest mock for @shopify/react-native-skia. The shipped jestSetup targets the
 * commonjs build, but our resolver loads lib/module (ESM) — so map the module
 * here instead. Canvas renders its children; paint components are null; the
 * Skia path builder is a minimal chainable stub. Tests can still override with
 * jest.doMock (e.g. skiaAvailability probes).
 */
const React = require("react");
const { View } = require("react-native");

const makePath = () => ({});

// Paths are immutable: builders draw, then build() or detach() the path.
const makeBuilder = () => {
  const builder = {
    moveTo: () => builder,
    lineTo: () => builder,
    addCircle: () => builder,
    close: () => builder,
    build: makePath,
    detach: makePath,
  };
  return builder;
};

const Canvas = ({ children, ...rest }) => React.createElement(View, rest, children);

// The system face `matchFont` hands back: every glyph 6.6 wide, ids by code point.
const systemFont = {
  measureText: (text) => ({ x: 0, y: 0, width: Array.from(text).length * 6.6, height: 11 }),
  getGlyphIDs: (text) => Array.from(text).map((char) => char.codePointAt(0)),
  getGlyphWidths: (ids) => ids.map(() => 6.6),
  setSubpixel: () => {},
  setLinearMetrics: () => {},
};
const Group = ({ children }) => (children ?? null);
const Null = () => null;

module.exports = {
  __esModule: true,
  Canvas,
  Group,
  Path: Null,
  Circle: Null,
  RoundedRect: Null,
  DashPathEffect: Null,
  Text: Null,
  Glyphs: Null,
  Fill: Null,
  Shader: Null,
  Skia: {
    Path: { Make: makePath },
    PathBuilder: { Make: makeBuilder, MakeFromPath: makeBuilder },
    XYWHRect: (x, y, width, height) => ({ x, y, width, height }),
    // A compiled shader stand-in: callers only check it is non-null.
    RuntimeEffect: { Make: (sksl) => ({ sksl }) },
    Color: () => new Float32Array([0, 0, 0, 1]),
  },
  useFont: () => null,
  // A bundled face's read never lands: labels wait, as before a face is in. A test that
  // draws them mocks `@/components/rich/skia/skiaFont` or this.
  loadData: () => new Promise(() => {}),
  matchFont: () => systemFont,
};
