/**
 * The system short of memory (iOS): the app lets go of what it can rebuild, and nothing else.
 */
import { AppState } from "react-native";

import { clearFormulaWidthCache } from "@/components/rich/mathColumn";
import { clearFenceScanMemo } from "@/lib/fence/scan";
import { dropReadyLinkPreviews } from "@/lib/links/preview";
import { clearDisplayDollarsMemo } from "@/lib/markdown/displayDollars";
import { clearSettledMarkdownMemo } from "@/lib/markdown/preprocessStream";
import { clearSvgMathCache } from "@/lib/math/svgMath";
import { relieveMemory, watchMemoryWarnings } from "@/lib/power/memoryRelief";
import { releaseAwayInlineWebViews } from "@/lib/preview/webViewResidency";

jest.mock("@/components/rich/mathColumn", () => ({ clearFormulaWidthCache: jest.fn() }));
jest.mock("@/lib/fence/scan", () => ({ clearFenceScanMemo: jest.fn() }));
jest.mock("@/lib/links/preview", () => ({ dropReadyLinkPreviews: jest.fn() }));
jest.mock("@/lib/markdown/displayDollars", () => ({ clearDisplayDollarsMemo: jest.fn() }));
jest.mock("@/lib/markdown/preprocessStream", () => ({ clearSettledMarkdownMemo: jest.fn() }));
jest.mock("@/lib/math/svgMath", () => ({ clearSvgMathCache: jest.fn() }));
jest.mock("@/lib/preview/webViewResidency", () => ({ releaseAwayInlineWebViews: jest.fn() }));

const RELIEVERS = [
  releaseAwayInlineWebViews,
  dropReadyLinkPreviews,
  clearSvgMathCache,
  clearSettledMarkdownMemo,
  clearFenceScanMemo,
  clearDisplayDollarsMemo,
  clearFormulaWidthCache,
] as jest.Mock[];

beforeEach(() => jest.clearAllMocks());
afterEach(() => jest.restoreAllMocks());

it("lets go of every store that can be rebuilt", () => {
  relieveMemory();
  for (const relieve of RELIEVERS) expect(relieve).toHaveBeenCalledTimes(1);
});

it("relieves memory on each warning while it watches, and not after", () => {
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
  for (const relieve of RELIEVERS) expect(relieve).toHaveBeenCalledTimes(2);
  stop();
  expect(remove).toHaveBeenCalledTimes(1);
});
