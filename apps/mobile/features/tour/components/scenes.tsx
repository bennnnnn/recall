/**
 * The tour's three scenes. Each works the app's own parts: the message box, the scanner, the
 * calculator (its keys type, and its answer row works the sum out) and the chat's reply.
 */
import { useEffect, useState } from "react";
import { Image } from "react-native";
import { useTranslation } from "react-i18next";

import { AttachmentSourceSheet } from "@/features/attachments/components/AttachmentSourceSheet";
import { calculatorRowPoint, keyPoint, plusPoint, scanPoint, sendPoint } from "@/features/chat/components/tour/composerPoints";
import { TourChat } from "@/features/chat/components/tour/TourChat";
import { TourComposer } from "@/features/chat/components/tour/TourComposer";
import { useTourDraft } from "@/features/chat/components/tour/useTourDraft";
import { scanSendPoint, shutterPoint } from "@/features/scanner/components/tour/scannerPoints";
import { TourScanner, type ScanPhase } from "@/features/scanner/components/tour/TourScanner";
import { Finger } from "@/features/tour/components/Finger";
import { useScript, type Step } from "@/features/tour/hooks/useScript";
import { useStreamedText } from "@/features/tour/hooks/useStreamedText";
import { useTourFinger } from "@/features/tour/hooks/useTourFinger";
import { recordedReplies } from "@/features/tour/model/recordedReplies";
import { useLatestRef } from "@/lib/latestRef";
import type { Stage } from "@/lib/tourStage";

export type SceneProps = {
  stage: Stage;
  /** On screen, with nothing over it. */
  playing: boolean;
  /** Reduce Motion: the scene's end, with no waits. */
  instant: boolean;
  onDone: () => void;
};

/** The end of a scene stays this long before the next. */
const REST_MS = 2600;
const SCAN_REPLY_MS = 3500;
const ANSWER_MS = 5000;

const EQUATION_PHOTO = Image.resolveAssetSource(require("@/assets/images/tour-equation.jpg"))?.uri;

const nothing = () => {};

function useDone(done: boolean, { playing, instant, onDone }: SceneProps): void {
  const finish = useLatestRef(onDone);
  useEffect(() => {
    if (!done || !playing || instant) return;
    const timer = setTimeout(() => finish.current(), REST_MS);
    return () => clearTimeout(timer);
  }, [done, finish, instant, playing]);
}

export function ScanScene(props: SceneProps) {
  const { stage, playing, instant } = props;
  const { i18n } = useTranslation();
  const { input, math } = useTourDraft();
  const { finger, tap, lift } = useTourFinger();
  const [phase, setPhase] = useState<ScanPhase | "chat" | "sent">("chat");
  useScript([
    ...tap(700, scanPoint(stage), () => setPhase("aiming")),
    { after: 200, run: lift },
    { after: 900, run: () => setPhase("found") },
    ...tap(500, shutterPoint(stage), () => setPhase("taking")),
    { after: 500, run: () => setPhase("taken") },
    ...tap(800, scanSendPoint(stage), () => setPhase("sent")),
    { after: 200, run: lift },
  ], { playing, instant });
  const sent = phase === "sent";
  const reply = useStreamedText(recordedReplies(i18n.language).scan, { started: sent, playing, instant, ms: SCAN_REPLY_MS });
  useDone(reply.done, props);
  return (
    <>
      {sent ? <TourChat stage={stage} sent="" photoUri={EQUATION_PHOTO} reply={reply.shown} done={reply.done} /> : null}
      {phase === "chat" || sent ? (
        <TourComposer stage={stage} input={input} math={math} streaming={sent && !reply.done} />
      ) : (
        <TourScanner stage={stage} phase={phase} />
      )}
      <Finger {...finger} />
    </>
  );
}

/** 3x + 5 = 20, key by key. */
const KEYS = ["digit-3", "var-x", "plus", "digit-5", "eq", "digit-2", "digit-0"];

export function CalculatorScene(props: SceneProps) {
  const { stage, playing, instant } = props;
  const { input, math, pressKey } = useTourDraft();
  const { finger, tap, lift } = useTourFinger();
  const [menuOpen, setMenuOpen] = useState(false);
  const [done, setDone] = useState(false);
  const typed = KEYS.flatMap((id): Step[] => tap(id === KEYS[0] ? 600 : 40, keyPoint(stage, math.padHeight, id), () => pressKey(id)));
  useScript([
    ...tap(700, plusPoint(stage), () => setMenuOpen(true)),
    ...tap(700, calculatorRowPoint(stage), () => {
      setMenuOpen(false);
      math.openMathBar();
    }),
    ...typed,
    { after: 400, run: lift },
    { after: 1200, run: () => setDone(true) },
  ], { playing, instant });
  useDone(done, props);
  return (
    <>
      <TourComposer stage={stage} input={input} math={math} streaming={false} />
      <AttachmentSourceSheet visible={menuOpen} onClose={nothing} onSelect={nothing} />
      <Finger {...finger} />
    </>
  );
}

const LETTER_MS = 55;

export function AskScene(props: SceneProps) {
  const { stage, playing, instant } = props;
  const { i18n } = useTranslation();
  const { question, answer } = recordedReplies(i18n.language);
  const { input, setInput, math } = useTourDraft();
  const { finger, tap, lift } = useTourFinger();
  const [sent, setSent] = useState(false);
  const letters = Array.from(question);
  useScript([
    ...letters.map((_, at): Step => ({ after: at === 0 ? 700 : LETTER_MS, run: () => setInput(letters.slice(0, at + 1).join("")) })),
    ...tap(400, sendPoint(stage), () => {
      setInput("");
      setSent(true);
    }),
    { after: 200, run: lift },
  ], { playing, instant });
  const reply = useStreamedText(answer, { started: sent, playing, instant, ms: ANSWER_MS });
  useDone(reply.done, props);
  return (
    <>
      {sent ? <TourChat stage={stage} sent={question} reply={reply.shown} done={reply.done} /> : null}
      <TourComposer stage={stage} input={input} math={math} streaming={sent && !reply.done} />
      <Finger {...finger} />
    </>
  );
}
