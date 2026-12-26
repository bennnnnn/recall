import { useCallback, useEffect, useMemo, useState } from "react";

import {
  CONVERTER_DEFAULT_DIGITS,
  appendConverterDigit,
  convertUnit,
  converterAskText,
  defaultUnits,
  findUnit,
  formatConvertNumber,
  type UnitCategory,
} from "@/features/chat/model/unitConverter";
import { selection as hapticSelection } from "@/lib/haptics";

type Conversion = {
  category: UnitCategory;
  fromId: string;
  toId: string;
  digits: string;
  /** The next digit starts a new number. */
  fresh: boolean;
  /** A swapped result's own value: `digits` shows it rounded. */
  exact?: number;
  /** What was typed before a swap: swapped back, it is there as typed. */
  typed?: string;
};

const START: Conversion = { category: "length", fromId: "m", toId: "cm", digits: CONVERTER_DEFAULT_DIGITS, fresh: true };

function converted({ digits, exact, fromId, toId }: Conversion): number | null {
  const parsed = exact ?? Number(digits);
  return Number.isFinite(parsed) ? convertUnit(parsed, fromId, toId) : null;
}

/** The number the question names: the one shown, and in full where it shows as `1.2346e+10`. */
function askedDigits({ digits, exact }: Conversion): string {
  return exact !== undefined && digits.includes("e") ? String(Number(exact.toPrecision(12))) : digits;
}

/** The Converter tab's conversion: its keys type it and the page above them shows it. */
export function useUnitConverter(active: boolean) {
  const [conversion, setConversion] = useState(START);
  // Opened again it shows the last conversion, so one whose send failed is still there; the
  // first digit starts a new number.
  useEffect(() => {
    if (!active) setConversion((now) => ({ ...now, fresh: true }));
  }, [active]);

  const typeKey = useCallback((key: string) => {
    hapticSelection();
    setConversion((now) => {
      // Emptied it is 1 again, a new number; 12 cut to 1 is still being typed.
      const digits = appendConverterDigit(now.digits, key, now.fresh);
      const exact = key === "±" && now.exact !== undefined ? -now.exact : undefined;
      return { ...now, digits, exact, typed: undefined, fresh: key === "AC" || (key === "back" && digits !== now.digits.slice(0, -1)) };
    });
  }, []);

  const swap = useCallback(() => {
    hapticSelection();
    setConversion((now) => {
      const swapped = { ...now, fromId: now.toId, toId: now.fromId };
      if (now.typed !== undefined) return { ...swapped, digits: now.typed, exact: undefined, typed: undefined };
      const value = converted(now);
      return value != null && Number.isFinite(value)
        ? { ...swapped, digits: formatConvertNumber(value), exact: value, typed: now.digits, fresh: false }
        : swapped;
    });
  }, []);

  const pickCategory = useCallback((category: UnitCategory) => {
    setConversion((now) => ({ ...now, typed: undefined, category, ...defaultUnits(category) }));
  }, []);

  const pickUnit = useCallback((side: "from" | "to", id: string) => {
    setConversion((now) => ({ ...now, typed: undefined, ...(side === "from" ? { fromId: id } : { toId: id }) }));
  }, []);

  return useMemo(() => {
    const from = findUnit(conversion.fromId);
    const to = findUnit(conversion.toId);
    const value = converted(conversion);
    return {
      active,
      category: conversion.category,
      from,
      to,
      digits: conversion.digits,
      result: value == null ? "—" : formatConvertNumber(value),
      /** What Send asks the chat. */
      question: from && to ? converterAskText(askedDigits(conversion), from.prompt, to.prompt) : null,
      typeKey,
      swap,
      pickCategory,
      pickUnit,
    };
  }, [active, conversion, typeKey, swap, pickCategory, pickUnit]);
}

export type UnitConverter = ReturnType<typeof useUnitConverter>;
