import type { ReactNode } from "react";
import { Text } from "react-native";

import { FallbackMarkdown } from "@/components/markdown/FallbackMarkdown";
import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

type Props = {
  resetKey: string;
  content: string;
  children: ReactNode;
};

/** The raw reply in body type and the theme's ink (bare Text was black in dark mode). */
function PlainFallbackText({ content }: { content: string }) {
  const t = useTheme();
  return <Text style={[Type.body, { color: t.assistantText }]}>{content}</Text>;
}

/**
 * Keeps a render error inside one reply: it falls back to plain markdown, and if that throws
 * too, to the raw text, so the crash stays in the bubble.
 */
export function MarkdownErrorBoundary({ resetKey, content, children }: Props) {
  return (
    <ResettableErrorBoundary
      area="markdown"
      resetKey={resetKey}
      fallback={
        <ResettableErrorBoundary
          area="markdown_fallback"
          resetKey={resetKey}
          fallback={<PlainFallbackText content={content} />}
        >
          <FallbackMarkdown content={content} />
        </ResettableErrorBoundary>
      }
    >
      {children}
    </ResettableErrorBoundary>
  );
}
