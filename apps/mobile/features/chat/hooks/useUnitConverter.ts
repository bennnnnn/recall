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
  /** The number before a swap: swapped back, it is there as it was. */
  before?: { digits: string; exact?: number };
  /** Moves on at every change of the number or a unit, undone or not. */
  edits: number;
};

const START: Conversion = { category: "length", fromId: "m", toId: "cm", digits: CONVERTER_DEFAULT_DIGITS, fresh: true, edits: 0 };

function converted({ digits, exact, fromId, toId }: Conversion): number | null {
  const parsed = exact ?? Number(digits);
  return Number.isFinite(parsed) ? convertUnit(parsed, fromId, toId) : null;
}

/** The number the question names: a swapped one in full, as the result on screen is worked from it. */
function askedDigits({ digits, exact }: Conversion): string {
  return exact === undefined ? digits : String(Number(exact.toPrecision(12)));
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
      return { ...now, digits, exact, before: undefined, edits: now.edits + 1, fresh: key === "AC" || (key === "back" && digits !== now.digits.slice(0, -1)) };
    });
  }, []);

  const swap = useCallback(() => {
    hapticSelection();
    setConversion((now) => {
      const swapped = { ...now, fromId: now.toId, toId: now.fromId, edits: now.edits + 1 };
      if (now.before) return { ...swapped, exact: undefined, ...now.before, before: undefined };
      const value = converted(now);
      return value != null && Number.isFinite(value)
        ? { ...swapped, digits: formatConvertNumber(value), exact: value, before: { digits: now.digits, exact: now.exact }, fresh: false }
        : swapped;
    });
  }, []);

  const pickCategory = useCallback((category: UnitCategory) => {
    setConversion((now) => ({ ...now, before: undefined, edits: now.edits + 1, category, ...defaultUnits(category) }));
  }, []);

  const pickUnit = useCallback((side: "from" | "to", id: string) => {
    setConversion((now) => ({ ...now, before: undefined, edits: now.edits + 1, ...(side === "from" ? { fromId: id } : { toId: id }) }));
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
      edits: conversion.edits,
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
