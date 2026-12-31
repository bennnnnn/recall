/**
 * A diagram's labels arrive with its face, however that face's read went. A circuit that
 * settled while the face's one read failed drew its wires and no label for the rest of
 * the session (Skia's `useFont`, read per canvas, kept a failed read); the same diagram in
 * the next reply drew them. The face is read once a session now and tried again
 * (`skiaFont.ts`), and every diagram drawn without it gets its labels when it lands.
 */
import { act, render } from "@testing-library/react-native";

import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import { PhysicsDiagram } from "@/components/rich/diagrams/PhysicsDiagram";
import { parsePhysicsDiagram, physicsDiagramIsAnimated } from "@/components/rich/diagrams/spec";
import { FACE_RETRY_DELAYS_MS, resetSkiaFontsForTest } from "@/components/rich/skia/skiaFont";
import type { DiagramKind } from "@/lib/physics/diagramKind";

import fieldFixture from "../../../../../../docs/fixtures/field_scenes.json";

const HIDDEN = { includeHiddenElements: true };

const mockLoadData = jest.fn<Promise<unknown>, [unknown]>();

jest.mock("@/lib/theme/motion", () => ({
  ...jest.requireActual("@/lib/theme/motion"),
  useReduceMotion: () => true,
  useReduceMotionSetting: () => true,
}));

jest.mock("@/components/markdown/LinkPreviewCard", () => ({ LinkPreviewCard: "LinkPreviewCard" }));

jest.mock("@shopify/react-native-skia", () => {
  const actual = jest.requireActual("@shopify/react-native-skia");
  const font = {
    measureText: (text: string) => ({ x: 0, y: 0, width: Array.from(text).length * 6.6, height: 11 }),
    getGlyphIDs: (text: string) => Array.from(text).map((char) => char.codePointAt(0) ?? 0),
    getGlyphWidths: (ids: number[]) => ids.map(() => 6.6),
    getSize: () => 12,
  };
  return {
    ...actual,
    loadData: (source: unknown) => mockLoadData(source),
    Skia: {
      ...actual.Skia,
      Typeface: { MakeFreeTypeFaceFromData: (data: unknown) => data },
      Font: () => font,
    },
  };
});

/** The fence the server sent for "A 4 ohm and a 6 ohm resistor in parallel across 12 V". */
const CIRCUIT = JSON.stringify({
  type: "circuit",
  title: "Circuit",
  bodies: [],
  x_min: 0,
  x_max: 10,
  y_min: 0,
  y_max: 10,
  arrows: [],
  centre: null,
  ground: false,
  incline_deg: null,
  vectors: [],
  beam: null,
  pivot: null,
  alt: "A 12 V battery across resistors of 4 Ω, 6 Ω in parallel: 2.4 Ω in total, driving 5 A.",
  title_key: "circuit",
  circuit: {
    source: { kind: "battery", label: "12 V" },
    load: {
      parallel: [
        { part: "resistor", label: "R₁ = 4 Ω" },
        { part: "resistor", label: "R₂ = 6 Ω" },
      ],
      label: "R = 2.4 Ω",
    },
    current: "I = 5 A",
  },
});

const OPEN = "```simulation\n";
const fieldScene = fieldFixture.scenes.find((item) => item.question === "a positive charge");
const FIELD = fieldScene?.fence.slice(OPEN.length, fieldScene.fence.lastIndexOf("\n```")) ?? "";

const DIAGRAMS: Record<DiagramKind, string> = {
  circuit: CIRCUIT,
  schematic: JSON.stringify({
    type: "schematic", title: "Flow", x_min: 0, y_min: 0, x_max: 320, y_max: 200,
    schematic: {
      strokes: [{ ink: "ink", width: 2, points: [[10, 20], [30, 20]] }],
      captions: [{ ink: "primary", x: 20, y: 12, text: "Flow" }],
      tracks: [{ ink: "primary", ring: false, samples: [[10, 30, 2], [30, 30, 2]] }],
    },
  }),
  rays: JSON.stringify({
    type: "rays",
    title: "Ray Diagram",
    x_min: -34,
    x_max: 24,
    y_min: -6,
    y_max: 6,
    optics: {
      element: "converging_lens",
      focal: 10,
      object: { x: -30, height: 4, label: "object" },
      image: { x: 15, height: -2, label: "image" },
      rays: [{ points: [[-30, 4], [0, 4], [15, -2]] }],
    },
  }),
  wave: JSON.stringify({
    type: "wave",
    title: "Wave",
    x_min: 0,
    x_max: 6,
    y_min: -0.9,
    y_max: 0.9,
    vectors: [{ anchor: [0, -0.7], dx: 1.5, dy: 0, label: "λ = 1.5 m", role: "measure" }],
    wave: {
      x: Array.from({ length: 31 }, (_, i) => i * 0.2),
      frames: Array.from({ length: 8 }, (_, f) =>
        Array.from({ length: 31 }, (_, i) => 0.5 * Math.sin(2 * Math.PI * ((i * 0.2) / 1.5 - f / 8))),
      ),
    },
  }),
  field: FIELD,
};

it("reserves playback space for a schematic only when it has sample tracks", () => {
  const animated = parsePhysicsDiagram(DIAGRAMS.schematic, "schematic");
  if (!animated || animated.kind !== "schematic") throw new Error("Missing schematic");
  expect(physicsDiagramIsAnimated(animated)).toBe(true);
  const row = JSON.parse(DIAGRAMS.schematic);
  row.schematic.tracks = [];
  const still = parsePhysicsDiagram(JSON.stringify(row), "schematic");
  if (!still) throw new Error("Missing still");
  expect(physicsDiagramIsAnimated(still)).toBe(false);
  expect(parsePhysicsDiagram(JSON.stringify({ ...row, field: {} }), "schematic")).toBeNull();
});

const TYPEFACE = { face: "source-sans" };

function reply(fence: string): string {
  return `The two resistors share the battery's 12 V.\n\n\`\`\`simulation\n${fence}\n\`\`\`\n\nThe total current is 5 A.\n`;
}

beforeEach(() => {
  jest.useFakeTimers();
  resetSkiaFontsForTest();
  mockLoadData.mockReset();
});

afterEach(() => {
  jest.useRealTimers();
});

describe("a diagram's labels", () => {
  it("come to the circuit a reply settled with, though the face's first read failed", async () => {
    mockLoadData.mockResolvedValueOnce(null).mockResolvedValue(TYPEFACE);
    const text = reply(CIRCUIT);
    const view = await render(<MarkdownContent content="" streaming />);
    // The scene is held while the reply streams.
    for (const cut of [text.indexOf("```"), text.indexOf("R₁"), text.length]) {
      await act(async () => {
        view.rerender(<MarkdownContent content={text.slice(0, cut)} streaming />);
      });
    }
    expect(view.queryByTestId("circuit-canvas")).toBeNull();

    await act(async () => {
      view.rerender(<MarkdownContent content={text} />);
    });
    expect(await view.findByTestId("circuit-canvas")).toBeTruthy();
    expect(view.getAllByTestId("diagram-part-resistor", HIDDEN)).toHaveLength(2);
    // Its one read came back empty: the wires, no labels yet.
    expect(view.queryByTestId("diagram-labels", HIDDEN)).toBeNull();

    await act(async () => {
      jest.advanceTimersByTime(FACE_RETRY_DELAYS_MS[0]);
    });
    expect(view.getByTestId("diagram-labels", HIDDEN)).toBeTruthy();
    expect(mockLoadData).toHaveBeenCalledTimes(2);
    await view.unmount();
  });

  it.each(Object.keys(DIAGRAMS) as DiagramKind[])(
    "come to a %s diagram drawn while its face was not in",
    async (kind) => {
      mockLoadData.mockResolvedValueOnce(null).mockResolvedValue(TYPEFACE);
      const view = await render(<PhysicsDiagram content={DIAGRAMS[kind]} kind={kind} />);
      await act(async () => {});
      expect(view.queryByTestId("physics-diagram-fallback")).toBeNull();
      expect(view.queryByTestId("diagram-labels", HIDDEN)).toBeNull();

      await act(async () => {
        jest.advanceTimersByTime(FACE_RETRY_DELAYS_MS[0]);
      });
      expect(view.getByTestId("diagram-labels", HIDDEN)).toBeTruthy();
      await view.unmount();
    },
  );

  it("are drawn with the first frame of a diagram after one that read the face", async () => {
    mockLoadData.mockResolvedValue(TYPEFACE);
    const first = await render(<PhysicsDiagram content={CIRCUIT} kind="circuit" />);
    await act(async () => {});
    expect(first.getByTestId("diagram-labels", HIDDEN)).toBeTruthy();

    const second = await render(<PhysicsDiagram content={CIRCUIT} kind="circuit" />);
    expect(second.getByTestId("diagram-labels", HIDDEN)).toBeTruthy();
    expect(mockLoadData).toHaveBeenCalledTimes(1);
  });
});
