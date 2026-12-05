/** `value` held to `[min, max]`. With `max` below `min`, `max` wins. */
export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}
