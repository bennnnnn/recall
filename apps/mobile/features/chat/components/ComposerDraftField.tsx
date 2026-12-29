import { useCallback, useRef, useState, type ReactNode, type Ref } from "react";
import { Pressable, ScrollView, StyleSheet, TextInput, useWindowDimensions, View, type ScrollViewInstance, type TextInputInstance, type ViewInstance } from "react-native";

import { LinearGradient } from "expo-linear-gradient";
import type { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { ConverterPage } from "@/features/chat/components/ConverterPage";
import { ComposerPlaceholder } from "@/features/chat/components/ComposerControls";
import { ComposerTextMeasure } from "@/features/chat/components/ComposerTextMeasure";
import { CaretPlaced, PAD_DRAFT_SIZE, PAD_LINE_HEIGHT } from "@/features/chat/components/mathDraftSize";
import { EmptyMathDraft, MathDraftPreview } from "@/features/chat/components/MathDraftPreview";
import { mathCardStyles } from "@/features/chat/components/MathLiveAnswer";
import type { useComposerFieldLayout } from "@/features/chat/hooks/useComposerFieldLayout";
import type { useComposerPaste } from "@/features/chat/hooks/useComposerPaste";
import type { UnitConverter } from "@/features/chat/hooks/useUnitConverter";
import type { useMathKeyboardInsert } from "@/features/chat/hooks/useMathKeyboardInsert";
import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { composerNativeInputTraits } from "@/features/chat/model/composerLogic";
import { caretAfterExpression, caretBeforeExpression } from "@/lib/math/keyboard/draftSlots";
import { useTheme, withAlpha } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { DYNAMIC_TYPE_MAX } from "@/lib/theme/type";

type Props = {
  input: string;
  inputRef: Ref<TextInputInstance>;
  prompt: string;
  s: ReturnType<typeof makeChatComposerStyles>;
  stacked: boolean;
  math: ReturnType<typeof useMathKeyboardInsert>;
  layout: ReturnType<typeof useComposerFieldLayout>;
  onFieldChange: ReturnType<typeof useComposerPaste>["onFieldChange"];
  onCloseAttachSheet: () => void;
  converter: UnitConverter;
  hasAttachment: boolean;
};

/** The controlled native field stays mounted while drawn maths takes its place. */
function ComposerNativeInput({
  input, inputRef, prompt, s, math, layout, onFieldChange, onCloseAttachSheet,
}: Omit<Props, "stacked" | "converter" | "hasAttachment">) {
  const { composerExpanded, textBoxHeight, field, fieldOverflows, onInputLayout, onInputContentSizeChange } = layout;
  const { showMathPreview } = math;
  const draftApi = useComposerDraftApiOptional();
  return (
    <TextInput
      ref={inputRef}
      testID="chat-composer-input"
      style={[
        s.input,
        composerExpanded
          ? s.inputExpanded
          : {
              height: textBoxHeight,
              minHeight: textBoxHeight,
              maxHeight: field.max,
              paddingTop: 0,
              paddingBottom: 0,
              textAlignVertical: "top" as const,
            },
        showMathPreview ? s.inputParked : null,
      ]}
      accessibilityLabel={prompt}
      maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}
      value={input}
      // Messaging traits while the system keyboard is up. The math
      // pad dismisses that keyboard before it takes the field, so
      // correction does not flip mid-word inside one native session.
      {...composerNativeInputTraits(math.mathBarOpen || showMathPreview)}
      onChangeText={onFieldChange}
      onLayout={onInputLayout}
      onContentSizeChange={onInputContentSizeChange}
      // The full-height editor (opened by the expand control or the maths pad) scrolls a draft
      // taller than it: with scrolling off its hidden lines could not be read or edited.
      scrollEnabled={fieldOverflows || composerExpanded}
      onSelectionChange={math.onSelectionChange}
      selection={
        showMathPreview
          ? (math.forcedSelection ?? math.selection)
          : undefined
      }
      caretHidden={showMathPreview || math.mathBarOpen}
      pointerEvents={showMathPreview || math.mathBarOpen ? "none" : "auto"}
      showSoftInputOnFocus={!math.resumeMathOnFocus}
      onFocus={() => {
        draftApi?.noteFieldFocused();
        onCloseAttachSheet();
        math.onComposerFocus();
      }}
      multiline
      returnKeyType="default"
    />
  );
}

const PAGE_FADE = Space.lg;
/** Room kept between the caret and the page's edge as the page follows it. */
const CARET_MARGIN = 24;

/** On the math keyboard's page a draft of many lines scrolls over the answer, following its caret. */
function DraftPage({ scrolls, caretAtEnd, children }: { scrolls: boolean; caretAtEnd: boolean; children: ReactNode }) {
  const ref = useRef<ScrollViewInstance>(null);
  const content = useRef<ViewInstance>(null);
  const shown = useRef({ top: 0, height: 0 });
  const follow = useCallback((caret: ViewInstance) => {
    if (!content.current) return;
    caret.measureLayout(content.current, (_x, y, _width, height) => {
      const { top, height: page } = shown.current;
      if (!page) return;
      const up = Math.max(0, y - CARET_MARGIN);
      const down = y + height + CARET_MARGIN - page;
      if (up < top) ref.current?.scrollTo({ y: up, animated: false });
      else if (down > top) ref.current?.scrollTo({ y: down, animated: false });
    });
  }, []);
  const { bg } = useTheme();
  const [scrolled, setScrolled] = useState(false);
  if (!scrolls) return children;
  return (
    <View style={styles.page}>
    <ScrollView
      ref={ref}
      testID="math-draft-page"
      style={styles.page}
      bounces={false}
      keyboardShouldPersistTaps="handled"
      scrollEventThrottle={16}
      onScroll={(event) => {
        shown.current.top = event.nativeEvent.contentOffset.y;
        setScrolled(shown.current.top > 0);
      }}
      onLayout={(event) => { shown.current.height = event.nativeEvent.layout.height; }}
      onContentSizeChange={() => {
        if (caretAtEnd) ref.current?.scrollToEnd({ animated: false });
      }}
    >
      <CaretPlaced.Provider value={follow}>
        <View ref={content} collapsable={false}>{children}</View>
      </CaretPlaced.Provider>
    </ScrollView>
    {/* One page with the row above: what scrolls up fades out, never cut by an edge. */}
    {scrolled ? <LinearGradient colors={[bg, withAlpha(bg, 0)]} style={styles.fade} pointerEvents="none" testID="math-draft-page-fade" /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  page: { flexGrow: 0, flexShrink: 1 },
  fade: { position: "absolute", top: 0, left: 0, right: 0, height: PAGE_FADE },
  // Laid out as it was, so the draft and the field's focus are there when its page is back.
  underConverter: { ...StyleSheet.absoluteFill, opacity: 0 },
});

const keepDraft = () => {};

/** The draft's visual editor: native text, drawn maths, and the caret between the two. */
export function ComposerDraftField(props: Props) {
  const { input, inputRef, prompt, s, stacked, math, layout, onFieldChange, onCloseAttachSheet, converter, hasAttachment } = props;
  const { composerExpanded, inputContentWidth, onTextMeasure, field } = layout;
  const { mathBarOpen, showMathPreview } = math;
  const padLine = PAD_LINE_HEIGHT * useWindowDimensions().fontScale;
  const showEmptyCaret = mathBarOpen && !converter.active && !showMathPreview && !input.trim();
  return (
    <>
    {converter.active ? <ConverterPage converter={converter} /> : null}
    <Pressable
      key="draft"
      pointerEvents={converter.active ? "none" : "auto"}
      accessibilityElementsHidden={converter.active}
      importantForAccessibility={converter.active ? "no-hide-descendants" : "auto"}
      style={[
        s.inputField,
        // Keeps one line on the field's midline. Extra lines grow above the caret.
        { paddingBottom: field.slack / 2 },
        stacked && s.inputFieldStacked,
        composerExpanded && s.inputFieldExpanded, mathBarOpen && mathCardStyles.field,
        converter.active && styles.underConverter,
      ]}
      testID="chat-composer-field"
      accessible={false} // a tap area; screen readers reach the text field inside
      onPress={() => {
        if (math.mathBarOpen) return;
        if (showMathPreview || math.resumeMathOnFocus) math.openMathBar(); // drawn maths edit on the pad
      }}
    >
      {showMathPreview ? (
        <DraftPage scrolls={mathBarOpen} caretAtEnd={math.selection.start >= caretAfterExpression(input)}>
        <MathDraftPreview
          input={input}
          size={mathBarOpen ? PAD_DRAFT_SIZE : undefined}
          lineHeight={mathBarOpen ? padLine : undefined}
          caret={math.selection.start}
          onMoveCaret={(pos) => {
            if (math.mathBarOpen) {
              math.moveCaret(pos);
              return;
            }
            const before = caretBeforeExpression(input);
            const after = caretAfterExpression(input);
            if (pos <= before) math.moveCaret(0);
            else if (pos >= after) math.moveCaret(input.length);
            else math.moveCaret(pos);
            math.openMathBar();
          }}
        />
        </DraftPage>
      ) : null}
      {showEmptyCaret ? <EmptyMathDraft size={PAD_DRAFT_SIZE} lineHeight={padLine} /> : null}
      <ComposerTextMeasure
        key={layout.measureKey}
        text={input}
        width={inputContentWidth}
        onMeasure={onTextMeasure}
      />
      <ComposerNativeInput
        input={input} inputRef={inputRef} prompt={prompt} s={s} math={math} layout={layout}
        // A keyboard plugged into the phone never types into the draft it cannot be seen in.
        onFieldChange={converter.active ? keepDraft : onFieldChange} onCloseAttachSheet={onCloseAttachSheet}
      />
      {input || showMathPreview || mathBarOpen ? null : <ComposerPlaceholder bottom={field.slack / 2} hasAttachment={hasAttachment} />}
    </Pressable>
    </>
  );
}
