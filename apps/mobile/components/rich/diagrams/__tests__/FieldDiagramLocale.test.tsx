/**
 * A wire's field is titled from its key in the reader's language: the fence's English
 * title is only the fallback, so this file's `t` reads Spanish (review of #3126).
 */
import { render } from "@testing-library/react-native";

import { PhysicsDiagram } from "@/components/rich/diagrams/PhysicsDiagram";
import es from "@/lib/i18n/es.json";

import fixture from "../../../../../../docs/fixtures/field_scenes.json";

jest.mock("react-i18next", () => {
  const spanish: Record<string, string> = jest.requireActual("@/lib/i18n/es.json");
  const t = (key: string, options?: { defaultValue?: string }) =>
    spanish[key] ?? options?.defaultValue ?? key;
  return {
    useTranslation: () => ({ t, i18n: { language: "es", resolvedLanguage: "es" }, ready: true }),
    initReactI18next: { type: "3rdParty", init: () => undefined },
  };
});

const OPEN = "```simulation\n";

it("titles a wire's field in the reader's language", async () => {
  const found = fixture.scenes.find((item) => item.question === "a wire carrying a current out of the page");
  const raw = found!.fence.slice(OPEN.length, found!.fence.lastIndexOf("\n```"));
  const { getByText, queryByText } = await render(<PhysicsDiagram content={raw} kind="field" />);
  expect(getByText(es["rich.scene_title_magnetic_field"])).toBeTruthy();
  expect(queryByText("Magnetic Field")).toBeNull();
});
