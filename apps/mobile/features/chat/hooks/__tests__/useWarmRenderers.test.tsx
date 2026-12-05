import { act, renderHook } from "@testing-library/react-native";

import { preloadFigures } from "@/components/rich/LazyHeavyRich";
import {
  DISPLAY_MATHS_MARKERS,
  FIGURE_MARKERS,
  FIGURE_PHASES,
  useWarmRenderers,
  WARM_RENDERER_AFTER_MS,
} from "@/features/chat/hooks/useWarmRenderers";
import type { Message } from "@/lib/api";
import { warmSvgMath } from "@/lib/math/svgMath";
import { publishStreamingDraft } from "@/features/chat/model/streamingDraftStore";

declare const __dirname: string;

jest.mock("@/lib/math/svgMath", () => ({ warmSvgMath: jest.fn() }));
jest.mock("@/components/rich/LazyHeavyRich", () => ({ preloadFigures: jest.fn() }));

const message = (content: string): Message =>
  ({ id: content, role: "assistant", content, model: null, created_at: "2026-10-01T10:00:00Z" }) as Message;
const PLAIN = [message("Here is a plan for your week."), message("Inline $x^2$ only.")];
const DISPLAY = [message("The roots are\n\n$$x = \\frac{-b \\pm \\sqrt{\\Delta}}{2a}$$")];

beforeEach(() => {
  jest.useFakeTimers();
  jest.mocked(warmSvgMath).mockClear();
  jest.mocked(preloadFigures).mockClear();
  publishStreamingDraft(null);
});
afterEach(() => {
  publishStreamingDraft(null);
  jest.useRealTimers();
});

async function idle(ms = WARM_RENDERER_AFTER_MS + 100) {
  await act(async () => {
    jest.advanceTimersByTime(ms);
  });
}

describe("useWarmRenderers: display maths", () => {
  it("never loads the maths renderer for a chat without display maths", async () => {
    await renderHook(() => useWarmRenderers(PLAIN));
    await idle(60_000);
    expect(warmSvgMath).not.toHaveBeenCalled();
  });

  it("loads it once a thread with display maths has settled and gone idle", async () => {
    await renderHook(() => useWarmRenderers(DISPLAY));
    await idle(WARM_RENDERER_AFTER_MS - 1);
    expect(warmSvgMath).not.toHaveBeenCalled();
    await idle(100);
    expect(warmSvgMath).toHaveBeenCalledTimes(1);
  });

  it("loads it when the reply streaming in starts display maths, a marker split across flushes too", async () => {
    await renderHook(() => useWarmRenderers(PLAIN));
    await act(async () => {
      publishStreamingDraft({ content: "We integrate: \\in" });
    });
    await idle();
    expect(warmSvgMath).not.toHaveBeenCalled();
    await act(async () => {
      publishStreamingDraft({ content: "We integrate: \\int_0^1 x\\,dx" });
    });
    await idle();
    expect(warmSvgMath).toHaveBeenCalledTimes(1);
  });

  it("does nothing for a chat that closes first", async () => {
    const { unmount } = await renderHook(() => useWarmRenderers(DISPLAY));
    await unmount();
    await idle(60_000);
    expect(warmSvgMath).not.toHaveBeenCalled();
  });
});

const SCENE = message('A ball is thrown.\n\n```simulation\n{"type":"projectile_motion"}\n```');
const GRAPH = message('Here is the parabola.\n\n```graph\n{"functions":["x^2"]}\n```');

describe("useWarmRenderers: figures", () => {
  it("never loads the figures for a chat that draws none, at launch or later", async () => {
    await renderHook(() => useWarmRenderers(PLAIN));
    await act(async () => {
      publishStreamingDraft({ content: "Here is a plan", status: "composing", phases: ["composing"] });
    });
    await idle(60_000);
    expect(preloadFigures).not.toHaveBeenCalled();
  });

  it.each([
    ["a scene", SCENE],
    ["a graph", GRAPH],
  ])("loads them once a thread holding %s has settled and gone idle", async (_label, figure) => {
    await renderHook(() => useWarmRenderers([...PLAIN, figure]));
    await idle(WARM_RENDERER_AFTER_MS - 1);
    expect(preloadFigures).not.toHaveBeenCalled();
    await idle(100);
    expect(preloadFigures).toHaveBeenCalledTimes(1);
    expect(warmSvgMath).not.toHaveBeenCalled();
  });

  it.each(["calculating", "physics"])(
    "loads them when the turn reads as %s, before its saved reply brings the figure",
    async (phase) => {
      await renderHook(() => useWarmRenderers(PLAIN));
      await act(async () => {
        publishStreamingDraft({ content: "", status: phase, phases: [phase] });
      });
      await idle();
      expect(preloadFigures).toHaveBeenCalledTimes(1);
    },
  );
});

describe("useWarmRenderers: a figure step replaced within one frame", () => {
  it("still loads the figures when the draft the store publishes already moved on to composing", async () => {
    await renderHook(() => useWarmRenderers(PLAIN));
    await act(async () => {
      publishStreamingDraft({ content: "x", phases: ["calculating", "composing"] });
    });
    await idle();
    expect(preloadFigures).toHaveBeenCalledTimes(1);
  });
});

describe("FIGURE_PHASES", () => {
  // The server names each subject's status; the phone reads maths' and physics' by name.
  it("are the statuses the server's maths and physics subjects send", () => {
    const { readFileSync } = jest.requireActual<{ readFileSync(path: string, encoding: "utf8"): string }>("node:fs");
    const { join } = jest.requireActual<{ join(...parts: string[]): string }>("node:path");
    const modules = join(__dirname, "..", "..", "..", "..", "..", "api", "app", "modules");
    const phaseOf = (subject: string) =>
      /status_phase: str = "(\w+)"/.exec(readFileSync(join(modules, subject, "subject.py"), "utf8"))?.[1];
    expect([...FIGURE_PHASES].sort()).toEqual([phaseOf("math"), phaseOf("physics")].sort());
  });
});

describe("FIGURE_MARKERS", () => {
  it.each(["```simulation\n{}", "```graph\n{}"])("finds %s", (text) => {
    expect(FIGURE_MARKERS.test(text)).toBe(true);
  });

  it.each(["```graphql\nquery {}", "a graph of y = x", "```geometry\n{}"])("leaves %s", (text) => {
    expect(FIGURE_MARKERS.test(text)).toBe(false);
  });
});

describe("DISPLAY_MATHS_MARKERS", () => {
  it.each([
    "$$x^2$$",
    "\\[x\\]",
    "\\begin{cases}",
    "```math\nx\n```",
    "```answer\n12\n```",
    "\\sum_{k=1}^n k",
    "\\lim_{x \\to 0}",
    "\\binom{5}{2}",
  ])("finds %s", (text) => {
    expect(DISPLAY_MATHS_MARKERS.test(text)).toBe(true);
  });

  it.each(["Inline $x^2$ and $y$.", "A price of $5 and $6.", "\\integer is not maths", "Plain prose."])(
    "leaves %s",
    (text) => {
      expect(DISPLAY_MATHS_MARKERS.test(text)).toBe(false);
    },
  );
});
