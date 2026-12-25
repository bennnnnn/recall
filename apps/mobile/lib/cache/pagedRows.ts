/**
 * The rows `shown` holds past the end of a fresh first page of the same list: those after the
 * page's last row, less any the page holds itself (`inPage`). Null when `shown` does not hold that
 * row as it is now (`same`): the page no longer leads into the rows below.
 */
export function rowsBelow<Row>(
  shown: readonly Row[],
  page: readonly Row[],
  { same, inPage }: { same: (a: Row, b: Row) => boolean; inPage: (row: Row) => boolean },
): Row[] | null {
  const last = page.at(-1);
  const at = last ? shown.findIndex((row) => same(last, row)) : -1;
  return at < 0 ? null : shown.slice(at + 1).filter((row) => !inPage(row));
}
