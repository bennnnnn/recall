import { MarkdownContent } from "@/components/markdown/MarkdownContent";
import { LinkPreviewTrust } from "@/components/markdown/LinkPreviewTrust";
import { formatAssistantMathExpr } from "@/lib/math/formatInput";

type Props = {
  content: string;
  streaming: boolean;
  /** The server presented `content` before saving it (isServerPresentedRow). */
  presented: boolean;
  /** The user message this reply answers: its links may show a preview. */
  userText: string | null;
  /** The reply's search sources: their links may show a preview too. */
  sources: readonly { url: string }[];
};

/**
 * An assistant reply's markdown. Only a link the user wrote or the server's
 * search returned may fetch a preview card; a link the model wrote on its own
 * stays a plain card (`lib/links/previewTrust.ts`). A worked reply says its answer
 * once, in its card under the working, as a textbook does (November 2026).
 */
export function ReplyMarkdown({ content, streaming, presented, userText, sources }: Props) {
  return (
    <LinkPreviewTrust userText={userText} sources={sources}>
      <MarkdownContent
        content={content}
        streaming={streaming}
        presented={presented}
        mathFormat={formatAssistantMathExpr}
      />
    </LinkPreviewTrust>
  );
}
