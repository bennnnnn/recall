import type { ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { FallbackFence } from "@/components/markdown/FallbackMarkdown";
import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import type { FenceReportName } from "@/lib/fence/reports";
import { reportFenceCrash } from "@/lib/sentry";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

/**
 * The fence's language and body: a block drawn from new ones starts clean. `fence` names
 * it in a crash report (`lib/fence/reports.ts`); the language and body never leave the phone.
 */
type Props = { lang: string; content: string; fence: FenceReportName; children: ReactNode };

/** One quiet line over the fallback, as a chart that cannot draw says so (ChartFallback). */
function FenceFallbackNote() {
  const { t } = useTranslation();
  const theme = useTheme();
  return (
    <View style={styles.note}>
      <Icon name="alert-circle" size={IconSize.sm} color={theme.textSecondary} />
      <Text style={[styles.noteText, { color: theme.textSecondary }]}>
        {t("rich.block_render_failed")}
      </Text>
    </View>
  );
}

/**
 * Keeps a render error inside one fenced block of a reply. Without it a chart,
 * quiz or molecule that threw reached the reply's boundary
 * (`MarkdownErrorBoundary`), and the whole reply, its prose and every other
 * block, dropped to plain markdown. Now only this block degrades: a note, then
 * the block as that crash fallback draws it (`FallbackFence`: code as plain
 * code, a chart or molecule named, never a JSON dump). Reported once, tagged with the
 * fence's id and never its body.
 */
export function FenceErrorBoundary({ lang, content, fence, children }: Props) {
  return (
    <ResettableErrorBoundary
      area="fence"
      resetKey={`${lang}\n${content}`}
      report={(error, componentStack) => reportFenceCrash(fence, error, componentStack)}
      fallback={
        <View>
          <FenceFallbackNote />
          <FallbackFence lang={lang} content={content} />
        </View>
      }
    >
      {children}
    </ResettableErrorBoundary>
  );
}

const styles = StyleSheet.create({
  note: {
    flexDirection: "row",
    alignItems: "center",
    gap: Space.xs,
    marginBottom: Space.xs,
  },
  noteText: { ...Type.compact, flexShrink: 1 },
});
