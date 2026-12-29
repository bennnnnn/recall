/**
 * An email with code in its body, in a fence longer than any run it holds
 * (docs/fixtures/fence_body_rewrites.json): the whole reply, through the real markdown
 * pipeline, draws one email card. Before, a ```` fence holding ``` lines drew as prose, and
 * the draft lost its card and its Copy.
 */
import { render } from "@testing-library/react-native";

import cases from "../../../../../docs/fixtures/fence_body_rewrites.json";
import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import "@/lib/i18n";

jest.unmock("react-i18next");
jest.mock("@/components/markdown/LinkPreviewCard", () => {
  const { Text } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinkPreviewCard: ({ url }: { url: string }) => <Text>{url}</Text> };
});

type Rewrite = { name: string; expected: string };

it.each(cases as Rewrite[])("$name: the reply draws one email card", async ({ expected }) => {
  const { getAllByLabelText } = await render(<MarkdownContent content={expected} />);
  expect(getAllByLabelText("Copy email")).toHaveLength(1);
});
