import { useMemo, useRef } from "react";
import { useWindowDimensions, View, type TextInputInstance } from "react-native";

import { useAuthToken } from "@/contexts/AuthContext";
import { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { ComposerAttachButton, ComposerMathTopRow, useComposerPrompt } from "@/features/chat/components/ComposerControls";
import { ComposerDraftField } from "@/features/chat/components/ComposerDraftField";
import { ComposerSendControls } from "@/features/chat/components/ComposerSendControls";
import { MathKeyboardBar } from "@/features/chat/components/MathKeyboardBar";
import { MathLiveAnswer, mathCardStyles } from "@/features/chat/components/MathLiveAnswer";
import { useComposerFieldLayout } from "@/features/chat/hooks/useComposerFieldLayout";
import type { useMathKeyboardInsert } from "@/features/chat/hooks/useMathKeyboardInsert";
import { useUnitConverter } from "@/features/chat/hooks/useUnitConverter";
import { composerBottom } from "@/features/chat/components/tour/composerPoints";
import type { Stage } from "@/lib/tourStage";
import { useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";

type Math = ReturnType<typeof useMathKeyboardInsert>;

const nothing = () => {};

/**
 * The chat's message box, built from its own parts (the field, its buttons, the calculator and the
 * calculator's answer row) and laid out as ChatComposer lays them out. Not ChatComposer itself:
 * that one keeps the account's drafts and answers the + sheet, and the home's is under the tour.
 */
export function TourComposer({ stage, input, math, streaming }: { stage: Stage; input: string; math: Math; streaming: boolean }) {
  const theme = useTheme();
  const s = useMemo(() => makeChatComposerStyles(theme), [theme]);
  const token = useAuthToken();
  const { fontScale } = useWindowDimensions();
  const inputRef = useRef<TextInputInstance>(null);
  const prompt = useComposerPrompt();
  const converter = useUnitConverter(false);
  const open = math.mathBarOpen;
  const layout = useComposerFieldLayout({ input, draftRevision: 0, fontScale, mathPadOpen: open });
  const typed = input.trim() !== "";
  const buttons = (
    <View style={s.trailingControls}>
      <ComposerSendControls
        s={s}
        streaming={streaming}
        onStop={nothing}
        onSend={nothing}
        showSend={typed}
        sendBusy={false}
        isOffline={false}
        attachBusy={false}
        showMic={!typed && !open}
        voiceRecording={false}
        voiceTranscribing={false}
        onVoicePress={nothing}
        onScanPress={open ? undefined : nothing}
      />
    </View>
  );
  const fill = open && s.expandedFill;
  return (
    <View
      style={[s.composerBlock, { bottom: composerBottom(stage) }, open && [s.composerBlockExpanded, { top: Space.xs }]]}
      testID="tour-composer"
    >
      <View style={[s.composerAnchor, fill]}>
        <View style={[s.composer, fill]}>
          <View style={[s.inputStack, fill]}>
            <View style={fill}>
              <View style={[s.inputWrap, fill, open && s.inputWrapMath]}>
                {open ? <ComposerMathTopRow s={s} onBack={nothing} /> : null}
                <View style={[s.inputRowMain, open && s.inputRowMainExpanded]}>
                  {open ? null : <ComposerAttachButton s={s} voiceActive={false} disabled={false} onPress={nothing} />}
                  <ComposerDraftField
                    input={input}
                    inputRef={inputRef}
                    prompt={prompt}
                    s={s}
                    stacked={open}
                    math={math}
                    layout={layout}
                    onFieldChange={nothing}
                    onCloseAttachSheet={nothing}
                    converter={converter}
                    hasAttachment // no typed examples in it: the tour types here
                  />
                  {open ? null : buttons}
                </View>
                {open ? (
                  <View style={[s.controlsRow, mathCardStyles.controlsRow]}>
                    <MathLiveAnswer input={input} token={token} isOffline={false} />
                    {buttons}
                  </View>
                ) : null}
              </View>
            </View>
            {open ? (
              <MathKeyboardBar
                open
                height={math.padHeight}
                onInsert={nothing}
                onCaret={nothing}
                onAsk={nothing}
                onStop={nothing}
                streaming={false}
                askHeld={false}
                onBackspace={nothing}
                group="basics"
                onGroupChange={nothing}
                converter={converter}
              />
            ) : null}
          </View>
        </View>
      </View>
    </View>
  );
}
