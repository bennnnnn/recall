/**
 * The system short of memory (iOS): the app lets go of what it can rebuild, and nothing else:
 * never the link previews already shown (review of #3171).
 */
import { AppState } from "react-native";

import { clearFormulaWidthCache } from "@/components/rich/mathColumn";
import { clearFenceScanMemo } from "@/lib/fence/scan";
import { clearDisplayDollarsMemo } from "@/lib/markdown/displayDollars";
import { clearSettledMarkdownMemo } from "@/lib/markdown/preprocessStream";
import { clearSvgMathCache } from "@/lib/math/svgMath";
import { relieveMemory, watchMemoryWarnings } from "@/lib/power/memoryRelief";
import { releaseAwayInlineWebViews } from "@/lib/preview/webViewResidency";

declare const __dirname: string;

jest.mock("@/components/rich/mathColumn", () => ({ clearFormulaWidthCache: jest.fn() }));
jest.mock("@/lib/fence/scan", () => ({ clearFenceScanMemo: jest.fn() }));
jest.mock("@/lib/markdown/displayDollars", () => ({ clearDisplayDollarsMemo: jest.fn() }));
jest.mock("@/lib/markdown/preprocessStream", () => ({ clearSettledMarkdownMemo: jest.fn() }));
jest.mock("@/lib/math/svgMath", () => ({ clearSvgMathCache: jest.fn() }));
jest.mock("@/lib/preview/webViewResidency", () => ({ releaseAwayInlineWebViews: jest.fn() }));

const RELIEVERS = [
  releaseAwayInlineWebViews,
  clearSvgMathCache,
  clearSettledMarkdownMemo,
  clearFenceScanMemo,
  clearDisplayDollarsMemo,
  clearFormulaWidthCache,
] as jest.Mock[];

beforeEach(() => jest.clearAllMocks());
afterEach(() => jest.restoreAllMocks());

it("lets go of every store that can be rebuilt", async () => {
  await relieveMemory();
  for (const relieve of RELIEVERS) expect(relieve).toHaveBeenCalledTimes(1);
});

it("imports no presentation module at launch", () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- the file's own text
  const source = require("fs").readFileSync(`${__dirname}/../memoryRelief.ts`, "utf8") as string;
  expect(source).not.toMatch(/^import[^;]*from "@\/components\//m);
});

// Review of #3171: nothing failed with the root layout's watch deleted. The layout mounts
// the whole app (fonts, auth, navigation), so its text is held to the call instead.
it("is watched by the root layout, in an effect that stops it on unmount", () => {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- the layout's own text
  const layout = require("fs").readFileSync(`${__dirname}/../../../app/_layout.tsx`, "utf8") as string;
  expect(layout).toMatch(/^import \{ watchMemoryWarnings \} from "@\/lib\/power\/memoryRelief";$/m);
  expect(layout).toMatch(/^\s*useEffect\(\(\) => watchMemoryWarnings\(\), \[\]\);$/m);
});

it("relieves memory on each warning while it watches, and not after", async () => {
  let warn: () => void = () => undefined;
  const remove = jest.fn();
  const listen = jest.spyOn(AppState, "addEventListener").mockImplementation(((type: string, handler: () => void) => {
    expect(type).toBe("memoryWarning");
    warn = handler;
    return { remove };
  }) as never);
  const stop = watchMemoryWarnings();
  expect(listen).toHaveBeenCalledTimes(1);
  warn();
  warn();
  await new Promise<void>((resolve) => setImmediate(() => resolve()));
  for (const relieve of RELIEVERS) expect(relieve).toHaveBeenCalledTimes(2);
  stop();
  expect(remove).toHaveBeenCalledTimes(1);
});
