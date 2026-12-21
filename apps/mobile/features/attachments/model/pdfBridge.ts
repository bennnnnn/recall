import { EncodingType, readAsStringAsync } from "expo-file-system/legacy";

// One chunk in transit. The untrusted page supplies neither file paths nor read lengths.
const CHUNK_BYTES = 192 * 1024;
type Browser = { injectJavaScript: (source: string) => void };

export function pdfBridge(
  file: { pdf: string; size: number; signal: AbortSignal },
  position: { page: number; fraction: number },
  fail: (reason: "password" | "failed") => void,
) {
  let view: Browser | null = null;
  let next = 0;
  let reading = false;
  let revision = 0;
  return {
    ref(current: Browser | null) {
      view = current;
      next = 0;
      reading = false;
      revision++;
    },
    async onMessage({ nativeEvent: { data } }: { nativeEvent: { data: string } }) {
      if (!view || file.signal.aborted) return;
      if (data === "failed" || data === "password") return fail(data);
      if (next === file.size) {
        const match = /^page:([1-9]\d{0,8}):(\d{1,6})$/.exec(data);
        if (match) {
          position.page = Number(match[1]);
          position.fraction = Number(match[2]) / 1_000_000;
        }
        return;
      }
      if (reading || data !== "read:" + next) return;
      const mount = revision;
      reading = true;
      const length = Math.min(CHUNK_BYTES, file.size - next);
      try {
        const chunk = await readAsStringAsync(file.pdf, { encoding: EncodingType.Base64, position: next, length });
        if (mount !== revision || file.signal.aborted) return;
        // A truncated cache entry otherwise leaves the two sides waiting on different offsets.
        const padding = chunk.endsWith("==") ? 2 : chunk.endsWith("=") ? 1 : 0;
        if (chunk.length * 3 / 4 - padding !== length) throw new Error("Short PDF read");
        const start = next;
        next += length;
        view.injectJavaScript("window.receivePdf(" + start + "," + JSON.stringify(chunk) + "," + JSON.stringify({ page: position.page, fraction: position.fraction }) + ");true;");
      } catch (error) {
        if (mount !== revision || file.signal.aborted) return;
        console.warn("[pdf] preview read failed", error instanceof Error ? error.name : typeof error);
        fail("failed");
      } finally {
        if (mount === revision) reading = false;
      }
    },
  };
}
