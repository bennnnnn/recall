import { Suspense, useMemo, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useTranslation } from "react-i18next";

import { BaseGraphCanvas, type BaseGraph } from "@/components/rich/BaseGraphCanvas";
import { Icon } from "@/ui/icons/Icon";
import { ExplorerModal } from "@/components/rich/ExplorerModal";
import { GraphCanvas, GRAPH_AXIS_PAD } from "@/components/rich/GraphCanvas";
import { MathText } from "@/components/rich/MathText";
import { SkiaGraphCanvasLazy } from "@/components/rich/skia/SkiaGraphCanvasLazy";
import { CHART_HEIGHT, GRAPH_CARD_INSET, useFunctionPlotState } from "@/components/rich/useFunctionPlotState";
import { type DrawnSeries } from "@/components/rich/useInteractiveGraph";
import { CODE_FACE } from "@/lib/theme/fonts";
import { formatGraphExpr } from "@/lib/math/graphBlock";
import { xAxisInPi } from "@/lib/math/graphFit";
import { graphRelationLatex } from "@/lib/math/graphLatex";
import { type GraphSpec, graphAxisNames } from "@/lib/math/graphSpec";
import { IconSize } from "@/ui/icons/sizes";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { Theme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";

const MODAL_LIST_MAX = 220;
/** A legend row's text and its maths: one size. */
const LEGEND_SIZE = 15;
/** A legend row's height, as maths or as the field that edits it. */
const LEGEND_ROW_MIN = 28;

type Props = {
  base?: BaseGraph;
  spec: GraphSpec;
  chartWidth: number;
  styles?: {
    wrap: object;
    title: object;
  };
  theme: Theme;
};

export function InteractiveFunctionPlot({ spec, chartWidth, styles, theme, base }: Props) {
  const { t } = useTranslation();
  const plot = useFunctionPlotState(spec, chartWidth, theme, base);
  const { card, explorer, editor, points, verticalX } = plot;
  const explorerStyles = useMemo(() => makeExplorerStyles(theme), [theme]);
  const customTitle =
    !base && spec.title != null && spec.title.trim() !== "" && spec.title.trim() !== spec.expr
      ? formatGraphExpr(spec.title)
      : null;
  const seriesEditor = (rows: DrawnSeries[], mode: "card" | "modal") =>
    base || spec.type === "function" || spec.type === "vertical" ? (
      <SeriesList legend={base?.legend} rows={rows} theme={theme} styles={explorerStyles} editor={editor} mode={mode} variable={spec.variable ?? "x"} />
    ) : null;
  const cardHeight = base?.heightAt(card.width) ?? CHART_HEIGHT;
  return (
    <View
      style={[styles?.wrap, explorerStyles.card]}
      onLayout={card.onLayout}
      testID="graph-card"
    >
      {customTitle ? <Text style={styles?.title}>{customTitle}</Text> : null}
      {verticalX != null ? (
        <Text style={styles?.title}>{formatGraphExpr(spec.title ?? spec.expr)}</Text>
      ) : null}
      <Pressable
        onPress={plot.openExplorer}
        testID="graph-expand"
        accessibilityRole="button"
        accessibilityLabel={base ? `${base.description} ${t("rich.diagram_full_screen")}` : t("rich.graph_card_a11y", {
          expr: formatGraphExpr(spec.title?.trim() || spec.expr),
        })}
        accessibilityHint={t("rich.graph_expand_hint")}
        style={[explorerStyles.plotPress, { width: card.width, height: cardHeight }]}
      >
        <CardCanvas base={base} spec={spec} plot={plot} theme={theme} height={cardHeight} />
        <View
          style={explorerStyles.expandBadge}
          pointerEvents="none"
          testID="graph-expand-cue"
        >
          <Icon name="expand" size={IconSize.xs} color={theme.textSecondary} />
        </View>
      </Pressable>
      {plot.open ? null : seriesEditor(card.drawn, "card")}
      <ExplorerModal
        open={plot.open}
        onClose={plot.closeExplorer}
        theme={theme}
        insets={plot.insets}
        spec={spec}
        description={base?.description}
        clipId={explorer.clipId}
        plot={explorer.plot}
        onPlotLayout={explorer.onPlotLayout}
        bounds={explorer.viewport.bounds}
        gesture={explorer.viewport.gesture}
        drawn={explorer.drawn}
        points={points}
        verticalX={verticalX}
        canvas={base && plot.open ? (
          <BaseGraphCanvas base={base} {...explorer.plot} bounds={explorer.viewport.bounds}
            drawn={explorer.drawn} />
        ) : null}
        editor={seriesEditor(explorer.drawn, "modal")}
        skia={plot.skia}
        initialView={explorer.initialView}
        onCommitBounds={explorer.viewport.commitBounds}
      />
    </View>
  );
}

type CardProps = Pick<Props, "base" | "spec" | "theme"> & {
  plot: ReturnType<typeof useFunctionPlotState>;
  height: number;
};

function CardCanvas({ base, spec, theme, plot, height }: CardProps) {
  const { card, points, verticalX } = plot;
  if (base) {
    return <BaseGraphCanvas base={base} width={card.width} height={height} bounds={card.bounds}
      drawn={card.drawn} />;
  }
  const svgCard = (
    <GraphCanvas
      spec={spec}
      theme={theme}
      clipId={card.clipId}
      width={card.width}
      height={CHART_HEIGHT}
      bounds={card.bounds}
      drawn={card.drawn}
      points={points}
      verticalX={verticalX}
    />
  );
  return plot.skia ? (
    <Suspense fallback={svgCard}>
      <SkiaGraphCanvasLazy
        drawn={card.drawn}
        points={points}
        verticalX={verticalX}
        xName={graphAxisNames(spec).x}
        yName={graphAxisNames(spec).y}
        xInPi={xAxisInPi(spec)}
        width={card.width}
        height={CHART_HEIGHT}
        pad={GRAPH_AXIS_PAD}
        theme={theme}
        viewport={card.skiaViewport}
        testID="skia-graph-card"
      />
    </Suspense>
  ) : (
    svgCard
  );
}

type Editor = ReturnType<typeof useFunctionPlotState>["editor"];

function SeriesList({
  legend,
  rows,
  theme,
  styles,
  editor,
  mode,
  variable,
}: {
  legend?: BaseGraph["legend"];
  rows: DrawnSeries[];
  theme: Theme;
  styles: ReturnType<typeof makeExplorerStyles>;
  editor: Editor;
  mode: "card" | "modal";
  variable: string;
}) {
  const { t } = useTranslation();
  const { canAdd } = editor;
  const scrollRef = mode === "modal" ? editor.seriesListRef : undefined;
  const onAdd = mode === "modal" ? editor.addSeriesAndReveal : editor.addSeries;
  const body = (
    <>
      {legend}
      {rows.map((row) => (
        <SeriesRow
          key={row.id}
          row={row}
          theme={theme}
          styles={styles}
          variable={variable}
          onChangeExpr={(text) => editor.setExpr(row.id, text)}
          onToggle={() => editor.toggleVisible(row.id)}
          onRemove={() => editor.removeSeries(row.id)}
        />
      ))}
      {canAdd ? (
        <Pressable
          onPress={onAdd}
          testID="graph-add-function"
          accessibilityRole="button"
          accessibilityLabel={t("rich.graph_add_function")}
          hitSlop={{ top: 9, bottom: 9 }}
          style={styles.addBtn}
        >
          <Icon name="plus" size={IconSize.xs} color={theme.primary} />
          <Text style={styles.addText}>{t("rich.graph_add_function")}</Text>
        </Pressable>
      ) : null}
    </>
  );
  if (scrollRef) {
    return (
      <ScrollView
        ref={scrollRef}
        testID="graph-series-scroll"
        style={styles.modalList}
        contentContainerStyle={styles.modalListContent}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
      >
        {body}
      </ScrollView>
    );
  }
  return <View style={styles.list}>{body}</View>;
}

/**
 * A curve's row: its colour and its relation, drawn as maths (y = x² − 4x + 3). A tap puts
 * the field that edits it in its place, with the plain text, until it loses focus; a
 * relation the plot grammar cannot read, or none yet, stays the field. Never the field
 * under the maths: Android draws a field's text in a transparent colour (both showed,
 * Galaxy S23, 2026-11-09), and iOS taps and screen readers pass over a field hidden whole.
 */
function SeriesRow({
  row,
  theme,
  styles,
  variable,
  onChangeExpr,
  onToggle,
  onRemove,
}: {
  row: DrawnSeries;
  theme: Theme;
  styles: ReturnType<typeof makeExplorerStyles>;
  variable: string;
  onChangeExpr: (text: string) => void;
  onToggle: () => void;
  onRemove: () => void;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const inputId = row.locked ? "graph-expr-input" : `graph-expr-input-${row.id}`;
  const latex = editing || row.invalid ? null : graphRelationLatex(row.expr, variable);
  useLiveAnnouncement(row.invalid ? t("rich.graph_invalid") : null);
  return (
    <View style={styles.row}>
      <View style={[styles.swatch, { backgroundColor: row.color, opacity: row.visible ? 1 : 0.35 }]} />
      <View style={styles.expr}>
        {latex != null ? (
          <Pressable
            onPress={() => setEditing(true)}
            testID={`${inputId}-math`}
            accessibilityRole="button"
            accessibilityLabel={`${t("rich.graph_expr_a11y")}, ${row.expr}`}
            style={[styles.exprMath, !row.visible && styles.dim]}
          >
            <MathText latex={latex} textColor={theme.text} fontSize={LEGEND_SIZE} />
          </Pressable>
        ) : (
          <TextInput
            value={row.expr}
            onChangeText={(text) => {
              setEditing(true);
              onChangeExpr(text);
            }}
            onFocus={() => setEditing(true)}
            onBlur={() => setEditing(false)}
            // Opened by a tap on its maths: the keyboard comes up at once.
            autoFocus={editing}
            autoCapitalize="none"
            autoCorrect={false}
            spellCheck={false}
            accessibilityLabel={t("rich.graph_expr_a11y")}
            testID={inputId}
            placeholder={t("rich.graph_expr_placeholder")}
            placeholderTextColor={theme.placeholder}
            style={[styles.input, row.invalid && styles.inputInvalid, !row.visible && styles.dim]}
          />
        )}
        {row.invalid ? (
          <Text style={styles.invalidNote} accessibilityLiveRegion="polite">
            {t("rich.graph_invalid")}
          </Text>
        ) : null}
      </View>
      {row.locked ? null : (
        <>
          <Pressable
            onPress={onToggle}
            testID={`graph-hide-${row.id}`}
            accessibilityRole="button"
            accessibilityLabel={row.visible ? t("rich.graph_hide_series") : t("rich.graph_show_series")}
            hitSlop={8}
            style={styles.iconBtn}
          >
            <Icon
              name={row.visible ? "eye" : "eye-off"}
              size={IconSize.sm}
              color={theme.textSecondary}
            />
          </Pressable>
          <Pressable
            onPress={onRemove}
            testID={`graph-remove-${row.id}`}
            accessibilityRole="button"
            accessibilityLabel={t("rich.graph_remove_series")}
            hitSlop={8}
            style={styles.iconBtn}
          >
            <Icon name="trash" size={IconSize.sm} color={theme.textSecondary} />
          </Pressable>
        </>
      )}
    </View>
  );
}

const makeExplorerStyles = (theme: Theme) =>
  StyleSheet.create({
    card: {
      alignSelf: "stretch",
      alignItems: "stretch",
      width: "100%",
      padding: GRAPH_CARD_INSET,
    },
    plotPress: {
      position: "relative",
      alignSelf: "stretch",
      borderWidth: 1,
      borderColor: theme.isDark ? theme.border : theme.primaryLight,
      borderRadius: Radius.md,
      backgroundColor: theme.surface,
      overflow: "hidden",
    },
    expandBadge: {
      position: "absolute",
      bottom: 8,
      right: 8,
      width: 28,
      height: 28,
      alignItems: "center",
      justifyContent: "center",
    },
    modalList: {
      flexGrow: 0,
      flexShrink: 1,
      maxHeight: MODAL_LIST_MAX,
    },
    modalListContent: {
      paddingHorizontal: Space.md,
      paddingTop: Space.xs,
      paddingBottom: Space.sm,
      gap: Space.xs,
    },
    list: {
      alignSelf: "stretch",
      marginTop: Space.xs,
      gap: Space.xs,
    },
    row: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
    },
    swatch: {
      width: 8,
      height: 8,
      borderRadius: Radius.full,
    },
    expr: {
      flex: 1,
    },
    input: {
      margin: 0,
      paddingVertical: 2,
      minHeight: LEGEND_ROW_MIN,
      ...CODE_FACE,
      fontSize: LEGEND_SIZE,
      color: theme.text,
    },
    inputInvalid: {
      color: theme.danger,
    },
    // The same height as the field it turns into, so a tap does not move the rows.
    exprMath: {
      minHeight: LEGEND_ROW_MIN,
      justifyContent: "center",
      alignItems: "flex-start",
    },
    invalidNote: {
      ...Type.caption,
      color: theme.danger,
    },
    dim: {
      opacity: 0.4,
    },
    iconBtn: {
      padding: Space.xxs,
    },
    addBtn: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xxs,
      alignSelf: "flex-start",
      paddingVertical: Space.xxs,
    },
    addText: {
      ...Type.label,
      color: theme.primary,
    },
  });
