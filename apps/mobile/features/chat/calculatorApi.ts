import { request } from "@/lib/api/client";

/** `value`: `latex` is the line to show. The other kinds are worded in the app's language. */
export type CalculatorAnswer = {
  kind: "value" | "no_solution" | "no_real_solution" | "all_real" | null;
  latex: string;
};

/** The server gives a solve five seconds, and a new key drops the call before that. */
const CALCULATE_TIMEOUT_MS = 9_000;

export const calculatorApi = {
  calculate: (token: string, draft: string, init?: RequestInit) =>
    request<CalculatorAnswer>(
      "/math/calculate",
      token,
      { method: "POST", body: JSON.stringify({ draft }), ...init },
      true,
      CALCULATE_TIMEOUT_MS,
    ),
};
