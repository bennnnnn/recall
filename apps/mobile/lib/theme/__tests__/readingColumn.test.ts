import { READING_COLUMN, readingColumnInset, readingWidth } from "@/lib/theme/space";

describe("readingColumnInset", () => {
  it("adds nothing on a phone", () => {
    expect(readingColumnInset(390)).toBe(0);
    expect(readingColumnInset(READING_COLUMN)).toBe(0);
  });

  it("centres a reading column on a tablet", () => {
    // iPad Pro 11-inch, portrait and landscape.
    expect(readingColumnInset(834)).toBe(37);
    expect(readingColumnInset(1210)).toBe(225);
  });

  it("measures the content as wide as the rows, on an odd width too (review of #3014)", () => {
    // iPad mini, landscape.
    expect(readingWidth(1133)).toBe(1133 - 2 * readingColumnInset(1133));
    expect(readingWidth(390)).toBe(390);
  });
});
