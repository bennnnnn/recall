/**
 * How a calculator value reads in the app's language: money in the fence's currency, a rate
 * as a percent, a term in years or months, a date as "Oct 16".
 */

import type { ValueFormat } from "@/lib/money/calculator";
import type { Translate } from "@/lib/i18n/translate";

type FormatContext = {
  /** The app's language ("en", "hi"); Intl falls back to English when it has no data. */
  locale: string;
  /** ISO 4217 code, or null to print a plain number. */
  currency: string | null;
  translate: Translate;
};

/**
 * A number format in the app's language. A language tag Intl rejects (it throws a RangeError)
 * falls back to English, so a number on screen never takes the screen down with it.
 */
export function numberFormat(locale: string, options: Intl.NumberFormatOptions = {}): Intl.NumberFormat {
  try {
    return new Intl.NumberFormat(locale, options);
  } catch {
    return new Intl.NumberFormat("en", options);
  }
}

/**
 * Cents for an amount that has them ($964.92, $23,761.44), whole units for a whole one
 * ($300,000): a sum of money is shown to the cent, as the reply above the card writes it.
 * A total of $23,761.44 showed as $23,761 under a reply saying $23,761.44 (walkthrough,
 * 2026-12-02). The amount is rounded to the cent first, a 5 up as the server's
 * `to_the_cent` rounds it, and only then read as whole or not; a currency with no minor
 * unit (yen) keeps none.
 */
function money(value: number, { locale, currency }: FormatContext): string {
  const cents = Math.round(Math.abs(value) * 100 + 1e-9) * Math.sign(value);
  const rounded = cents / 100;
  const minor = currencyDigits(locale, currency);
  const digits = cents % 100 === 0 ? 0 : minor;
  const options = { minimumFractionDigits: digits, maximumFractionDigits: digits };
  if (!currency) return numberFormat(locale, options).format(rounded);
  try {
    return numberFormat(locale, { ...options, style: "currency", currency }).format(rounded);
  } catch {
    return `${currency} ${numberFormat(locale, options).format(rounded)}`;
  }
}

/** How many decimals the currency writes (2 for dollars, 0 for yen); 2 when unknown. */
function currencyDigits(locale: string, currency: string | null): number {
  if (!currency) return 2;
  try {
    return numberFormat(locale, { style: "currency", currency }).resolvedOptions().maximumFractionDigits ?? 2;
  } catch {
    return 2;
  }
}

/** A rate as written, at most two decimals: "6.27%", "1%". */
export function formatPercent(value: number, locale: string): string {
  return numberFormat(locale, { style: "percent", maximumFractionDigits: 2 }).format(value / 100);
}

/** One value as the card shows it. */
export function formatCalculatorValue(
  value: number,
  kind: ValueFormat,
  context: FormatContext,
): string {
  switch (kind) {
    case "money":
      return money(value, context);
    case "percent":
      return formatPercent(value, context.locale);
    case "years": {
      const count = Math.round(value * 10) / 10;
      return context.translate("money.years_count", { count });
    }
    case "months": {
      // A last part-month is still a month to pay.
      const count = Math.max(0, Math.ceil(value - 1e-9));
      return context.translate("money.months_count", { count });
    }
    case "number":
      return numberFormat(context.locale, { maximumFractionDigits: 2 }).format(value);
  }
}
