import { parseSchematic, sampleAt, type Schematic, type Track } from "@/lib/physics/schematic";
import { diagramKind } from "@/lib/physics/diagramKind";

const track: Track = { ink: "primary", ring: false, samples: [[1, 1, 0], [319, 200, 4]] };
const scene: Schematic = {
  strokes: [{ ink: "muted", width: 1, points: [[0, 0], [320, 200]] }],
  captions: [{ ink: "ink", x: 160, y: 40, text: "λ = 500 nm" }],
  tracks: [track],
};

it("recognizes saved diagrams and accepts still and animated drawings", () => {
  expect(diagramKind(JSON.stringify({ type: "schematic", schematic: scene }))).toBe("schematic");
  expect(parseSchematic(scene)).toEqual(scene);
  const still = { ...scene, tracks: [] };
  expect(parseSchematic(still)).toEqual(still);
});

it("clamps the shared clock and never interpolates across a wrap", () => {
  for (const t of [-1, 0, 0.49]) expect(sampleAt(track.samples, t)).toEqual([1, 1, 0]);
  for (const t of [0.5, 1, 2]) expect(sampleAt(track.samples, t)).toEqual([319, 200, 4]);
});

it.each([
  { tracks: [track, { ...track, samples: [...track.samples, [0, 0, 0]] }] },
  { tracks: [{ ...track, samples: [[0, 0, 0], [Infinity, 2, 3]] }] },
  { tracks: [{ ...track, samples: [[0, 0, 0], [2, 2, -1]] }] },
  { tracks: Array(17).fill(track) },
  { strokes: [{ ...scene.strokes[0], points: [[0, 0], [321, 0]] }] },
  { strokes: [{ ...scene.strokes[0], width: NaN }] },
  { captions: [{ ...scene.captions[0], text: "x".repeat(45) }] },
  { captions: [{ ...scene.captions[0], ink: "unknown" }] },
])("refuses invalid geometry or playback %#", (patch) => {
  expect(parseSchematic({ ...scene, ...patch })).toBeNull();
});
