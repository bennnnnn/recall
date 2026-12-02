import { formatCalculatorValue, formatPercent, numberFormat } from "@/lib/money/format";

const translate = (key: string, options?: Record<string, unknown>) => `${key}:${String(options?.count)}`;
const en = { locale: "en", currency: "USD", translate };

describe("numberFormat", () => {
  it("formats in the app's language, and in English for a tag Intl rejects", () => {
    // Settings → Voice built its own formatter, which threw on such a tag.
    expect(numberFormat("fr").format(1.25)).toBe("1,25");
    expect(() => new Intl.NumberFormat("not a tag")).toThrow(RangeError);
    expect(numberFormat("not a tag").format(1.25)).toBe("1.25");
  });
});

describe("formatCalculatorValue", () => {
  it("prints money to the cent, thousands grouped", () => {
    expect(formatCalculatorValue(964.9185613395013, "money", en)).toBe("$964.92");
    expect(formatCalculatorValue(300000, "money", en)).toBe("$300,000.00");
    expect(formatCalculatorValue(47370.68, "money", en)).toBe("$47,370.68");
    expect(formatCalculatorValue(23761.435, "money", en)).toBe("$23,761.44");
    // Rounded to the cent, a 5 up (review, #2693).
    expect(formatCalculatorValue(10000.005, "money", en)).toBe("$10,000.01");
    expect(formatCalculatorValue(1234.995, "money", en)).toBe("$1,235.00");
    // Yen has no minor unit.
    expect(formatCalculatorValue(98765.43, "money", { ...en, currency: "JPY" })).toBe("¥98,765");
    // Rounded once, to the yen: never to the cent first (91962.4965 is ¥91,962; review, #2702).
    expect(formatCalculatorValue(91962.4965, "money", { ...en, currency: "JPY" })).toBe("¥91,962");
    expect(formatCalculatorValue(1500.4999, "money", { ...en, currency: "JPY" })).toBe("¥1,500");
    expect(formatCalculatorValue(500, "money", en)).toBe("$500.00");
    // A 0% loan's interest of -1e-12 (review, #2702).
    expect(formatCalculatorValue(-1e-12, "money", en)).toBe("$0.00");
  });

  it("uses the app's language and the fence's currency", () => {
    const euros = formatCalculatorValue(1851.06, "money", { ...en, locale: "fr", currency: "EUR" });
    expect(euros.replace(/\s/g, " ")).toBe("1 851,06 €");
  });

  it("prints a plain number when the fence names no currency", () => {
    expect(formatCalculatorValue(1851.06, "money", { ...en, currency: null })).toBe("1,851.06");
  });

  it("falls back to the code when the currency is unknown to Intl", () => {
    expect(formatCalculatorValue(12.5, "money", { ...en, currency: "ZZZ" })).toMatch(/12\.50/);
  });

  it("prints a rate as a percent with at most two decimals", () => {
    expect(formatCalculatorValue(6.27, "percent", en)).toBe("6.27%");
    expect(formatCalculatorValue(1, "percent", en)).toBe("1%");
    expect(formatPercent(6.275, "fr")).toMatch(/^6,28\s?%$/);
  });

  it("counts years and months, a last part-month as a month", () => {
    expect(formatCalculatorValue(30, "years", en)).toBe("money.years_count:30");
    expect(formatCalculatorValue(34.23, "months", en)).toBe("money.months_count:35");
    expect(formatCalculatorValue(12, "months", en)).toBe("money.months_count:12");
  });
});
