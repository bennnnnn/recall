/** Server-owned teaching pictures. The client draws the spec and does not recompute it. */

import { parseJsonRecord } from "@/lib/fence/json";

export type TeachingSpec = {
  type: string;
  answer: string;
  speech: string;
  [key: string]: unknown;
};

const TYPES = new Set([
  "place_value",
  "number_bond",
  "ten_frame",
  "array",
  "number_line_move",
  "fraction_bar",
  "fraction_line",
  "decimal_compare",
  "rounding",
  "polynomial_division",
  "unit_circle",
  "box_plot",
  "frequency_table",
  "stem_leaf",
  "histogram",
  "scatter",
  "probability_tree",
  "transformation",
  "counting",
]);

export function parseTeaching(raw: string): TeachingSpec | null {
  const data = parseJsonRecord(raw);
  if (!data || typeof data.type !== "string" || !TYPES.has(data.type)) return null;
  if (typeof data.answer !== "string" || typeof data.speech !== "string" || !data.speech.trim()) {
    return null;
  }
  if (data.type === "fraction_bar") {
    const rows = data.rows;
    if (!Array.isArray(rows) || rows.length < 2 || rows.length > 3) return null;
    for (const row of rows) {
      if (
        !row || typeof row.label !== "string" ||
        !Number.isInteger(row.slots) || row.slots < 1 || row.slots > 144 ||
        !Number.isInteger(row.filled) || row.filled < 0 || row.filled > row.slots
      ) return null;
    }
  }
  if (data.type === "counting") {
    const { operation, first, second, result, object, manual } = data;
    if (
      typeof operation !== "string" ||
      !["add", "subtract", "multiply", "divide"].includes(operation) ||
      typeof object !== "string" ||
      !object.trim() ||
      object.length > 8 ||
      (manual !== undefined && typeof manual !== "boolean") ||
      ![first, second, result].every(
        (n) => typeof n === "number" && Number.isInteger(n) && n >= 0 && n <= 30,
      ) ||
      Number(second) > 10 ||
      (operation !== "divide" && Number(first) > 10) ||
      (operation === "divide" && second === 0) ||
      (operation === "multiply" && (first === 0 || second === 0)) ||
      data.answer !== String(result)
    )
      return null;
  }
  return data as TeachingSpec;
}

export function teachingSpeech(raw: string): string | null {
  return parseTeaching(raw)?.speech ?? null;
}
