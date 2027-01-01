/** The solver assigns each atom to a formula unit on each side. These positions
 * illustrate the tally only. They describe neither bonds nor a mechanism. */
import { isJsonRecord } from "@/lib/fence/json";

export type Transfer = { element: string; reactant: number; product: number };
type Side = "reactant" | "product";
type Point = { x: number; y: number };
type Box = Point & { width: number; height: number };
export const ATOM = 24;
const GAP = 8;

export function parseTransfers(
  raw: unknown,
  rows: { element: string; left: number; right: number }[],
): Transfer[] | undefined {
  if (!Array.isArray(raw) || !raw.length || raw.length > 24) return;
  const transfers: Transfer[] = [];
  const counts = new Map<string, number>();
  const validIndex = (n: unknown): n is number =>
    typeof n === "number" && Number.isInteger(n) && n >= 0 && n < raw.length;
  for (const item of raw) {
    if (!isJsonRecord(item)) return;
    const { element, reactant, product } = item;
    if (typeof element !== "string" || !/^[A-Z][a-z]?$/.test(element)) return;
    if (!validIndex(reactant) || !validIndex(product)) return;
    transfers.push({ element, reactant, product });
    counts.set(element, (counts.get(element) ?? 0) + 1);
  }
  for (const row of rows) {
    if (row.left !== row.right || counts.get(row.element) !== row.left) return;
    counts.delete(row.element);
  }
  return counts.size ? undefined : transfers;
}

/** Pack whole groups on each line. A wide formula unit wraps inside its own box. */
function pack(atoms: Transfer[], side: Side, width: number, top: number) {
  const slots: Point[] = [];
  const boxes: Box[] = [];
  const groups = new Map<number, number[]>();
  atoms.forEach((atom, i) => {
    const unit = atom[side];
    if (!groups.has(unit)) groups.set(unit, []);
    groups.get(unit)?.push(i);
  });
  const columns = Math.floor((width - GAP) / ATOM);
  let x = 0;
  let y = top;
  let bottom = top;
  for (const [, indices] of [...groups].sort(([a], [b]) => a - b)) {
    const w = Math.min(indices.length, columns) * ATOM + GAP;
    const h = Math.ceil(indices.length / columns) * ATOM + GAP;
    if (x + w > width) {
      x = 0;
      y = bottom + GAP;
    }
    boxes.push({ x, y, width: w, height: h });
    indices.forEach((index, pos) => {
      slots[index] = {
        x: x + GAP / 2 + (pos % columns) * ATOM,
        y: y + GAP / 2 + Math.floor(pos / columns) * ATOM,
      };
    });
    x += w + GAP;
    bottom = Math.max(bottom, y + h);
  }
  return { slots, boxes, bottom };
}

export function atomLayout(atoms: Transfer[], width: number) {
  if (!Number.isFinite(width) || width < ATOM * 4 + GAP) return null;
  const start = pack(atoms, "reactant", width, 0);
  const end = pack(atoms, "product", width, start.bottom + ATOM);
  return {
    height: end.bottom,
    boxes: [...start.boxes, ...end.boxes],
    paths: atoms.map(({ element }, i) => ({ element, from: start.slots[i], to: end.slots[i] })),
  };
}
