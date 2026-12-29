import { pcm16AtRate, pcm16Base64, pcm16Db } from "@/lib/audio/pcm";

it("joins chunks into one base64 text with no break between its slices", () => {
  const samples = Int16Array.from({ length: 20_001 }, (_, i) => (i * 37) % 30_000);
  const text = pcm16Base64([samples.slice(0, 7), samples.slice(7)]);
  const bytes = Uint8Array.from(atob(text), (char) => char.charCodeAt(0));
  expect(new Int16Array(bytes.buffer)).toEqual(samples);
  expect(pcm16Base64([])).toBe("");
});

it("reads loudness in dBFS, silence as no reading", () => {
  const half = new Int16Array(100).fill(16_384);
  expect(pcm16Db(half, "average")).toBeCloseTo(-6.02, 1);
  const click = new Int16Array(100);
  click[3] = 16_384;
  expect(pcm16Db(click, "peak")).toBeCloseTo(-6.02, 1);
  expect(pcm16Db(click, "average")).toBeLessThan(-20);
  expect(pcm16Db(new Int16Array(10), "average")).toBe(-160);
});

it("lowers a recording's rate by averaging, and leaves a lower one alone", () => {
  expect([...pcm16AtRate(Int16Array.of(3, 6, 9, -3, -6, -9), 48_000, 16_000)]).toEqual([6, -6]);
  const second = new Int16Array(44_100).fill(500);
  expect([...new Set(pcm16AtRate(second, 44_100, 16_000))]).toEqual([500]);
  expect(pcm16AtRate(second, 44_100, 16_000)).toHaveLength(16_000);
  expect(pcm16AtRate(second, 8_000, 16_000)).toBe(second);
});
