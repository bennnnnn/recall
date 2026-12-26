/** Native replace range: prev[at:at+removed] → added. */
export function nativeEditRange(
  prev: string,
  next: string,
): { at: number; removed: string; added: string } | null {
  if (prev === next) return null;
  let i = 0;
  const minLen = Math.min(prev.length, next.length);
  while (i < minLen && prev[i] === next[i]) i += 1;
  let pe = prev.length;
  let ne = next.length;
  while (pe > i && ne > i && prev[pe - 1] === next[ne - 1]) {
    pe -= 1;
    ne -= 1;
  }
  return { at: i, removed: prev.slice(i, pe), added: next.slice(i, ne) };
}

/** After closing the math bar, sit after the last `$...$` (or at end). */
export function caretAfterMathBarClose(text: string): number {
  const lastDollar = text.lastIndexOf("$");
  if (lastDollar === -1) return text.length;
  return lastDollar + 1;
}
