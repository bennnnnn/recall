import { fireEvent, render } from "@testing-library/react-native";

import { ChemistrySceneBlock } from "@/components/rich/ChemistrySceneBlock";
import { atomLayout } from "@/lib/chemistry/atomTransfer";
import { parseChemistryScene } from "@/lib/chemistry/scene";
import fixture from "../../../../../docs/fixtures/chemistry_replies.json";

const content = fixture.replies.balance_ammonia.reply.split("```chem_scene\n")[1]!.split("```")[0]!;
const raw = JSON.parse(content);

it("packs one atom per server assignment on both sides even after rotation", () => {
  const scene = parseChemistryScene(content);
  if (scene?.kind !== "balance" || !scene.transfers) throw Error("missing transfers");
  expect(scene.transfers).toHaveLength(8);
  for (const width of [104, 214, 460]) {
    const layout = atomLayout(scene.transfers, width)!;
    expect(layout.boxes).toHaveLength(6);
    for (const box of layout.boxes) expect(box.x + box.width).toBeLessThanOrEqual(width);
    for (const side of ["from", "to"] as const) {
      expect(new Set(layout.paths.map((path) => JSON.stringify(path[side]))).size).toBe(8);
    }
    for (const path of layout.paths) expect(path.to.y).toBeGreaterThan(path.from.y);
  }
});

it("renders the solved groups, and drops playback on recycling to an older tally", async () => {
  const view = await render(<ChemistrySceneBlock content={content} />);
  await fireEvent(view.getByTestId("atom-transfer"), "layout", { nativeEvent: { layout: { width: 300 } } });
  expect(view.getByTestId("atom-transfer-control")).toBeTruthy();
  expect(view.getAllByText("N", { includeHiddenElements: true })).toHaveLength(3);
  expect(view.getAllByText("H", { includeHiddenElements: true })).toHaveLength(7);
  await view.rerender(<ChemistrySceneBlock content={JSON.stringify({ ...raw, transfers: undefined })} />);
  expect(view.queryByTestId("atom-transfer-control")).toBeNull();
  expect(view.getAllByText("H", { includeHiddenElements: true })).toHaveLength(1);
});

it("keeps the tally without animating malformed or excessive transfers", () => {
  for (const transfers of [
    null, [], raw.transfers.slice(1), Array(25).fill(raw.transfers[0]),
    [{ ...raw.transfers[0], element: "C" }, ...raw.transfers.slice(1)],
    [{ ...raw.transfers[0], product: -1 }, ...raw.transfers.slice(1)],
  ]) {
    const scene = parseChemistryScene(JSON.stringify({ ...raw, transfers }));
    expect(scene?.kind).toBe("balance");
    if (scene?.kind === "balance") expect(scene.transfers).toBeUndefined();
  }
});
