/**
 * A canvas's bundled face is read once a session, shared, and read again when a read gives
 * nothing. Skia's own `useFont` read it per canvas and kept a failed read: that figure drew
 * its lines and never its labels, while the next one drew them.
 */
import { act, renderHook } from "@testing-library/react-native";

import { FACE_RETRY_DELAYS_MS, resetSkiaFontsForTest, useSkiaFont } from "@/components/rich/skia/skiaFont";

const mockLoadData = jest.fn<Promise<unknown>, [unknown]>();

jest.mock("@shopify/react-native-skia", () => ({
  loadData: (source: unknown) => mockLoadData(source),
  Skia: {
    Typeface: { MakeFreeTypeFaceFromData: (data: unknown) => data },
    Font: (typeface: unknown, size: number) => ({ typeface, size }),
  },
}));

const FACE = 1;
const TYPEFACE = { face: "source-sans" };

beforeEach(() => {
  jest.useFakeTimers();
  resetSkiaFontsForTest();
  mockLoadData.mockReset();
});

afterEach(() => {
  jest.useRealTimers();
});

describe("useSkiaFont", () => {
  it("reads a face once for every figure that draws in it", async () => {
    mockLoadData.mockResolvedValue(TYPEFACE);
    const first = await renderHook(() => useSkiaFont(FACE, 12));
    const second = await renderHook(() => useSkiaFont(FACE, 14));
    await act(async () => {});
    expect(first.result.current).toEqual({ typeface: TYPEFACE, size: 12 });
    expect(second.result.current).toEqual({ typeface: TYPEFACE, size: 14 });
    expect(mockLoadData).toHaveBeenCalledTimes(1);
  });

  it("draws with a face already read from the first render", async () => {
    mockLoadData.mockResolvedValue(TYPEFACE);
    await renderHook(() => useSkiaFont(FACE, 12));
    await act(async () => {});
    const sizes: (unknown | null)[] = [];
    await renderHook(() => {
      const font = useSkiaFont(FACE, 12);
      sizes.push(font);
      return font;
    });
    expect(sizes[0]).toEqual({ typeface: TYPEFACE, size: 12 });
  });

  // The circuit that drew no labels: its one read came back empty, and it kept that.
  it("tries a read that gave nothing again, and the waiting figure gets its face", async () => {
    mockLoadData.mockResolvedValueOnce(null).mockResolvedValue(TYPEFACE);
    const { result } = await renderHook(() => useSkiaFont(FACE, 12));
    await act(async () => {});
    expect(result.current).toBeNull();

    await act(async () => {
      jest.advanceTimersByTime(FACE_RETRY_DELAYS_MS[0]);
    });
    expect(mockLoadData).toHaveBeenCalledTimes(2);
    expect(result.current).toEqual({ typeface: TYPEFACE, size: 12 });
  });

  it("tries again after a read that throws", async () => {
    mockLoadData.mockRejectedValueOnce(new Error("offline")).mockResolvedValue(TYPEFACE);
    const { result } = await renderHook(() => useSkiaFont(FACE, 12));
    await act(async () => {});
    await act(async () => {
      jest.advanceTimersByTime(FACE_RETRY_DELAYS_MS[0]);
    });
    expect(result.current).toEqual({ typeface: TYPEFACE, size: 12 });
  });

  it("stops trying on its own after the last delay; the next figure reads it again", async () => {
    mockLoadData.mockResolvedValue(null);
    const first = await renderHook(() => useSkiaFont(FACE, 12));
    for (const delay of FACE_RETRY_DELAYS_MS) {
      await act(async () => {
        jest.advanceTimersByTime(delay);
      });
    }
    await act(async () => {
      jest.advanceTimersByTime(60_000);
    });
    expect(mockLoadData).toHaveBeenCalledTimes(FACE_RETRY_DELAYS_MS.length + 1);

    mockLoadData.mockResolvedValue(TYPEFACE);
    await renderHook(() => useSkiaFont(FACE, 12));
    await act(async () => {});
    expect(first.result.current).toEqual({ typeface: TYPEFACE, size: 12 });
  });

  it("no longer tries once no figure waits for it", async () => {
    mockLoadData.mockResolvedValue(null);
    const { unmount } = await renderHook(() => useSkiaFont(FACE, 12));
    await act(async () => {});
    await unmount();
    await act(async () => {
      jest.advanceTimersByTime(60_000);
    });
    expect(mockLoadData).toHaveBeenCalledTimes(1);
  });

  it("reads nothing for no face", async () => {
    const { result } = await renderHook(() => useSkiaFont(null, 12));
    expect(result.current).toBeNull();
    expect(mockLoadData).not.toHaveBeenCalled();
  });
});
