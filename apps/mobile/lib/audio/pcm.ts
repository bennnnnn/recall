/** 16-bit PCM read from a live microphone: its loudness, and as text for a socket frame. */

/** `btoa` over slices: one `String.fromCharCode` call takes only so many arguments. */
const SLICE = 8_190; // a multiple of 3, so the slices' base64 joins with no padding between

export function pcm16Base64(chunks: readonly Int16Array[]): string {
  const total = chunks.reduce((sum, chunk) => sum + chunk.byteLength, 0);
  const bytes = new Uint8Array(total);
  let at = 0;
  for (const chunk of chunks) {
    bytes.set(new Uint8Array(chunk.buffer, chunk.byteOffset, chunk.byteLength), at);
    at += chunk.byteLength;
  }
  let out = "";
  for (let i = 0; i < bytes.length; i += SLICE) {
    out += btoa(String.fromCharCode(...bytes.subarray(i, i + SLICE)));
  }
  return out;
}

/** The loudness of `samples` in dBFS: their average power, or their loudest (`peak`). */
export function pcm16Db(samples: Int16Array, kind: "average" | "peak"): number {
  let sum = 0;
  let peak = 0;
  for (const sample of samples) {
    const size = Math.abs(sample);
    if (size > peak) peak = size;
    sum += sample * sample;
  }
  const level = kind === "peak" ? peak : Math.sqrt(sum / Math.max(1, samples.length));
  return level > 0 ? 20 * Math.log10(level / 32_768) : -160;
}
